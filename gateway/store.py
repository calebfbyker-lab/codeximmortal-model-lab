"""Task/artifact store for the SAM gateway. SQLite or Postgres, shared SQL core.

State machine: queued -> leased -> completed | failed. A lease that expires
returns the task to queued; after MAX_ATTEMPTS the task fails instead.
"""
import json
import os
import secrets
import sqlite3
import time
import uuid


def valid_uuid4(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return str(parsed) == value and parsed.version == 4


class TaskStore:
    def __init__(self, kind: str, target: str):
        if kind not in ("sqlite", "postgres"):
            raise ValueError(f"unknown store kind {kind!r}")
        self.kind = kind
        self.target = target
        for statement in self._schema():
            self._run(statement, commit=True)

    @classmethod
    def from_env(cls) -> "TaskStore":
        url = os.environ.get("DATABASE_URL", "").strip()
        if url:
            return cls("postgres", url)
        path = os.environ.get("GATEWAY_DB_PATH", "").strip() or "/tmp/sam-gateway.sqlite3"
        return cls("sqlite", path)

    def _schema(self):
        pg = self.kind == "postgres"
        double = "DOUBLE PRECISION" if pg else "REAL"
        return [
            f"""CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                operation TEXT NOT NULL,
                input_b64 TEXT NOT NULL,
                state TEXT NOT NULL,
                attempt INTEGER NOT NULL,
                lease_token TEXT,
                lease_expires_at {double},
                idempotency_key TEXT NOT NULL UNIQUE,
                result_json TEXT,
                error_json TEXT,
                created_at {double} NOT NULL,
                updated_at {double} NOT NULL)""",
            f"""CREATE TABLE IF NOT EXISTS artifacts (
                task_id TEXT NOT NULL,
                name TEXT NOT NULL,
                content_b64 TEXT NOT NULL,
                created_at {double} NOT NULL,
                PRIMARY KEY (task_id, name))""",
        ]

    def _run(self, sql: str, params=(), commit=False):
        sql = sql if self.kind == "sqlite" else sql.replace("?", "%s")
        if self.kind == "sqlite":
            conn = sqlite3.connect(self.target, timeout=5)
        else:
            import psycopg2
            conn = psycopg2.connect(self.target)
        try:
            cursor = conn.cursor()
            cursor.execute(sql, params)
            rows = []
            if cursor.description:
                columns = [d[0] for d in cursor.description]
                rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
            count = cursor.rowcount
            if commit:
                conn.commit()
            return count, rows
        finally:
            conn.close()

    def submit(self, operation: str, input_b64: str, idempotency_key: str):
        pg = self.kind == "postgres"
        verb = "INSERT" + ("" if pg else " OR IGNORE")
        conflict = " ON CONFLICT (idempotency_key) DO NOTHING" if pg else ""
        task_id, now = str(uuid.uuid4()), time.time()
        count, _ = self._run(
            f"{verb} INTO tasks (task_id, operation, input_b64, state, attempt,"
            f" idempotency_key, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)"
            + conflict,
            (task_id, operation, input_b64, "queued", 0, idempotency_key, now, now),
            commit=True)
        if count == 0:
            _, rows = self._run("SELECT * FROM tasks WHERE idempotency_key=?",
                                (idempotency_key,))
            return rows[0]["task_id"], False
        return task_id, True

    def get(self, task_id: str):
        if not valid_uuid4(task_id):
            return None
        _, rows = self._run("SELECT * FROM tasks WHERE task_id=?", (task_id,))
        return rows[0] if rows else None

    def claim(self, lease_seconds: float, max_attempts: int):
        now = time.time()
        self._run("UPDATE tasks SET state='failed', error_json=?, lease_token=NULL,"
                  " lease_expires_at=NULL, updated_at=? WHERE state='leased'"
                  " AND lease_expires_at < ? AND attempt >= ?",
                  (json.dumps({"code": "lease_expired",
                               "detail": "lease expired after max attempts"}), now, now,
                   max_attempts), commit=True)
        self._run("UPDATE tasks SET state='queued', lease_token=NULL,"
                  " lease_expires_at=NULL, updated_at=? WHERE state='leased'"
                  " AND lease_expires_at < ?", (now, now), commit=True)
        _, rows = self._run("SELECT * FROM tasks WHERE state='queued'"
                            " ORDER BY created_at LIMIT 1")
        if not rows:
            return None
        row = rows[0]
        token, expires = secrets.token_urlsafe(24), now + lease_seconds
        count, _ = self._run("UPDATE tasks SET state='leased', attempt=attempt+1,"
                             " lease_token=?, lease_expires_at=?, updated_at=?"
                             " WHERE task_id=? AND state='queued'",
                             (token, expires, now, row["task_id"]), commit=True)
        if count == 0:
            return None
        row.update(state="leased", attempt=row["attempt"] + 1, lease_token=token,
                   lease_expires_at=expires, updated_at=now)
        return row

    def _finish(self, task_id: str, lease_token: str, column: str, payload) -> bool:
        now = time.time()
        count, _ = self._run(
            f"UPDATE tasks SET state=?, {column}=?, lease_token=NULL,"
            " lease_expires_at=NULL, updated_at=? WHERE task_id=? AND state='leased'"
            " AND lease_token=?",
            ("completed" if column == "result_json" else "failed",
             json.dumps(payload), now, task_id, lease_token), commit=True)
        return count == 1

    def complete(self, task_id, lease_token, result, artifacts: dict) -> bool:
        if not self._finish(task_id, lease_token, "result_json", result):
            return False
        now = time.time()
        for name, content_b64 in artifacts.items():
            self._run("INSERT INTO artifacts (task_id, name, content_b64, created_at)"
                      " VALUES (?,?,?,?)", (task_id, name, content_b64, now), commit=True)
        return True

    def fail(self, task_id, lease_token, error) -> bool:
        return self._finish(task_id, lease_token, "error_json", error)

    def get_artifact(self, task_id: str, name: str):
        _, rows = self._run("SELECT content_b64 FROM artifacts WHERE task_id=? AND name=?",
                            (task_id, name))
        return rows[0]["content_b64"] if rows else None
