"""SQLite task queue. Leases fence database writes, not operating-system effects."""
import json
import math
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Callable
from .contracts import (Task, Event, TaskNotFound, IdempotencyConflict,
                        LeaseLost, InvalidTransition)

SCHEMA_VERSION = 1
MAX_JSON_BYTES = 1_048_576
TERMINAL = frozenset({"completed", "failed", "cancelled"})


def _json(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False)
    if len(encoded.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValueError("JSON exceeds 1 MiB; store large artifacts separately")
    return encoded


def _name(value, field):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError(f"{field} must be a nonempty string <= 256 characters")
    return value


def _duration(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Lease duration must be numeric")
    if not math.isfinite(value) or not 0 < value <= 86400:
        raise ValueError("Lease duration must be finite and in (0, 86400]")
    return float(value)


class TaskStore:
    def __init__(self, path, *, clock: Callable[[], float] = time.time,
                 busy_timeout_ms=5000):
        if str(path) == ":memory:":
            raise ValueError("A persistent local database path is required")
        if isinstance(busy_timeout_ms, bool) or not isinstance(busy_timeout_ms, int) or busy_timeout_ms < 1:
            raise ValueError("busy_timeout_ms must be a positive integer")
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.busy_timeout_ms = busy_timeout_ms
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(str(self.path), isolation_level=None,
                                     timeout=self.busy_timeout_ms / 1000)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        connection.execute("PRAGMA synchronous=FULL")
        return connection

    @contextmanager
    def _transaction(self, *, write=False):
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _initialize(self):
        db = self._connect()
        try:
            mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if mode.lower() != "wal":
                raise RuntimeError("Could not enable WAL")
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise RuntimeError(f"Unsupported schema version: {version}")
            if version == 0:
                statements = [
                    """CREATE TABLE tasks (
                        task_id TEXT PRIMARY KEY,
                        idempotency_key TEXT NOT NULL UNIQUE,
                        request_json TEXT NOT NULL,
                        state TEXT NOT NULL CHECK(state IN
                          ('queued','running','cancelling','completed','failed','cancelled')),
                        attempt INTEGER NOT NULL DEFAULT 0 CHECK(attempt >= 0),
                        max_attempts INTEGER NOT NULL CHECK(max_attempts BETWEEN 1 AND 100),
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL,
                        lease_owner TEXT,
                        lease_token TEXT,
                        lease_expires_at REAL,
                        result_json TEXT,
                        error_json TEXT,
                        CHECK ((state IN ('running','cancelling') AND lease_owner IS NOT NULL
                                AND lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)
                            OR (state NOT IN ('running','cancelling') AND lease_owner IS NULL
                                AND lease_token IS NULL AND lease_expires_at IS NULL))
                    )""",
                    """CREATE TABLE events (
                        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                        task_id TEXT NOT NULL REFERENCES tasks(task_id),
                        kind TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )""",
                    "CREATE INDEX tasks_ready ON tasks(state, created_at, task_id)",
                    "CREATE INDEX events_task ON events(task_id, sequence)",
                    f"PRAGMA user_version={SCHEMA_VERSION}",
                ]
                for statement in statements:
                    db.execute(statement)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _now(self):
        value = float(self.clock())
        if not math.isfinite(value):
            raise ValueError("Clock must return finite epoch seconds")
        return value

    @staticmethod
    def _row(db, task_id):
        row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise TaskNotFound(task_id)
        return row

    @staticmethod
    def _task(row):
        return Task(task_id=row["task_id"], request=json.loads(row["request_json"]),
                    state=row["state"], attempt=row["attempt"], max_attempts=row["max_attempts"],
                    created_at=row["created_at"], updated_at=row["updated_at"],
                    lease_owner=row["lease_owner"], lease_token=row["lease_token"],
                    lease_expires_at=row["lease_expires_at"],
                    result=json.loads(row["result_json"]) if row["result_json"] is not None else None,
                    error=json.loads(row["error_json"]) if row["error_json"] is not None else None)

    @staticmethod
    def _event(db, task_id, kind, payload, now):
        db.execute("INSERT INTO events(task_id,kind,payload_json,created_at) VALUES(?,?,?,?)",
                   (task_id, kind, _json(payload), now))

    @staticmethod
    def _owns(row, owner, token, now):
        if (row["state"] not in ("running", "cancelling")
                or row["lease_owner"] != owner or row["lease_token"] != token
                or row["lease_expires_at"] <= now):
            raise LeaseLost("Lease is expired, replaced, or does not belong to this worker")

    def create_task(self, request, *, idempotency_key, max_attempts=3):
        if not isinstance(request, dict):
            raise ValueError("request must be a dictionary")
        _name(idempotency_key, "idempotency_key")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 100:
            raise ValueError("max_attempts must be an integer in 1..100")
        encoded = _json(request)
        with self._transaction(write=True) as db:
            row = db.execute("SELECT * FROM tasks WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if row:
                if row["request_json"] != encoded or row["max_attempts"] != max_attempts:
                    raise IdempotencyConflict("Key was used for a different request or retry policy")
                return self._task(row)
            now, task_id = self._now(), str(uuid.uuid4())
            db.execute("""INSERT INTO tasks(task_id,idempotency_key,request_json,state,
                          max_attempts,created_at,updated_at) VALUES(?,?,?,'queued',?,?,?)""",
                       (task_id, idempotency_key, encoded, max_attempts, now, now))
            self._event(db, task_id, "task.created", {}, now)
            return self._task(self._row(db, task_id))

    def get_task(self, task_id):
        with self._transaction() as db:
            return self._task(self._row(db, task_id))

    def claim_next(self, owner, *, lease_seconds=60):
        _name(owner, "owner")
        duration = _duration(lease_seconds)
        with self._transaction(write=True) as db:
            row = db.execute("SELECT * FROM tasks WHERE state='queued' ORDER BY created_at,task_id LIMIT 1").fetchone()
            if row is None:
                return None
            now, token = self._now(), str(uuid.uuid4())
            db.execute("""UPDATE tasks SET state='running', attempt=attempt+1, updated_at=?,
                          lease_owner=?,lease_token=?,lease_expires_at=? WHERE task_id=?""",
                       (now, owner, token, now + duration, row["task_id"]))
            self._event(db, row["task_id"], "task.claimed",
                        {"owner": owner, "attempt": row["attempt"] + 1}, now)
            return self._task(self._row(db, row["task_id"]))

    def heartbeat(self, task_id, owner, token, *, lease_seconds=60):
        duration = _duration(lease_seconds)
        with self._transaction(write=True) as db:
            row, now = self._row(db, task_id), self._now()
            self._owns(row, owner, token, now)
            if row["state"] == "cancelling":
                raise InvalidTransition("Cancellation requested; stop and acknowledge")
            expires = max(row["lease_expires_at"], now + duration)
            db.execute("UPDATE tasks SET lease_expires_at=?,updated_at=? WHERE task_id=?",
                       (expires, now, task_id))
            return self._task(self._row(db, task_id))

    def _finish(self, task_id, owner, token, state, *, result=None, error=None, retry=False):
        result_json = _json(result) if result is not None else None
        error_json = _json(error) if error is not None else None
        with self._transaction(write=True) as db:
            row, now = self._row(db, task_id), self._now()
            self._owns(row, owner, token, now)
            if row["state"] == "cancelling" and state != "cancelled":
                raise InvalidTransition("Cancellation must be acknowledged, not completed")
            if state == "cancelled" and row["state"] != "cancelling":
                raise InvalidTransition("No cancellation was requested")
            target = "queued" if retry and row["attempt"] < row["max_attempts"] else state
            db.execute("""UPDATE tasks SET state=?,updated_at=?,result_json=?,error_json=?,
                          lease_owner=NULL,lease_token=NULL,lease_expires_at=NULL WHERE task_id=?""",
                       (target, now, result_json, error_json, task_id))
            self._event(db, task_id, "task." + ("retry_queued" if target == "queued" else target),
                        {"attempt": row["attempt"]}, now)
            return self._task(self._row(db, task_id))

    def complete(self, task_id, owner, token, result):
        """Coordinator calls only after required verification; store cannot verify artifacts."""
        return self._finish(task_id, owner, token, "completed", result=result)

    def fail(self, task_id, owner, token, error, *, retry=False):
        """Retry only if the coordinator established repeat-safe execution."""
        if not isinstance(retry, bool):
            raise ValueError("retry must be a boolean")
        return self._finish(task_id, owner, token, "failed", error=error, retry=retry)

    def request_cancel(self, task_id):
        with self._transaction(write=True) as db:
            row, now = self._row(db, task_id), self._now()
            if row["state"] in TERMINAL or row["state"] == "cancelling":
                return self._task(row)
            target = "cancelled" if row["state"] == "queued" else "cancelling"
            db.execute("UPDATE tasks SET state=?,updated_at=? WHERE task_id=?", (target, now, task_id))
            self._event(db, task_id, "task.cancel_requested", {"state": target}, now)
            return self._task(self._row(db, task_id))

    def acknowledge_cancel(self, task_id, owner, token):
        """Caller must first ensure the execution process tree is stopped."""
        return self._finish(task_id, owner, token, "cancelled")

    def reap_expired(self, *, retry_safe=False, limit=100):
        """Default fails expired work; never assumes unknown side effects are repeat-safe.

        retry_safe=True is for dedicated repeat-safe queues AFTER worker termination.
        """
        if not isinstance(retry_safe, bool) or isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("Invalid recovery options")
        changed = []
        with self._transaction(write=True) as db:
            now = self._now()
            rows = db.execute("""SELECT * FROM tasks WHERE state IN ('running','cancelling')
                               AND lease_expires_at<=? ORDER BY lease_expires_at,task_id LIMIT ?""",
                              (now, limit)).fetchall()
            for row in rows:
                if row["state"] == "cancelling":
                    target = "cancelled"
                elif retry_safe and row["attempt"] < row["max_attempts"]:
                    target = "queued"
                else:
                    target = "failed"
                db.execute("""UPDATE tasks SET state=?,updated_at=?,lease_owner=NULL,
                              lease_token=NULL,lease_expires_at=NULL,error_json=? WHERE task_id=?""",
                           (target, now, _json({"code": "lease_expired", "execution_outcome": "unknown"}), row["task_id"]))
                self._event(db, row["task_id"], "task.lease_expired", {"state": target}, now)
                changed.append(row["task_id"])
        return changed

    def list_events(self, task_id, *, after_sequence=0, limit=100):
        if (isinstance(after_sequence, bool) or not isinstance(after_sequence, int) or after_sequence < 0
                or isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000):
            raise ValueError("Invalid event pagination")
        with self._transaction() as db:
            self._row(db, task_id)
            rows = db.execute("""SELECT * FROM events WHERE task_id=? AND sequence>?
                               ORDER BY sequence LIMIT ?""", (task_id, after_sequence, limit)).fetchall()
            return [Event(row["sequence"], row["task_id"], row["kind"],
                          json.loads(row["payload_json"]), row["created_at"]) for row in rows]

    def backup_to(self, destination):
        """Use SQLite online backup, not a copy of the main file without its WAL."""
        destination = Path(destination).resolve()
        if destination == self.path or destination.exists():
            raise ValueError("Backup must use a new destination")
        destination.parent.mkdir(parents=True, exist_ok=True)
        source = self._connect()
        target = sqlite3.connect(str(destination))
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
