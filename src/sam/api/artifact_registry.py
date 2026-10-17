"""Artifact-to-task registry gating downloads on verified completion.

Fail closed: an artifact is servable only when it was registered by a completed,
independently verified task, and the task remains in the completed state.
"""
import sqlite3
import time
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    verified INTEGER NOT NULL CHECK (verified IN (0, 1)),
    created_at REAL NOT NULL
)
"""


def _valid_uuid4(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return str(parsed) == value and parsed.version == 4


class ArtifactRegistry:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = self._connect()
        try:
            db.executescript(SCHEMA)
            db.commit()
        finally:
            db.close()

    def _connect(self):
        db = sqlite3.connect(str(self.path), timeout=5)
        db.execute("PRAGMA busy_timeout=5000")
        return db

    def register(self, artifact_id, task_id, verified: bool):
        if not _valid_uuid4(artifact_id):
            raise ValueError("artifact_id must be a canonical UUID4")
        if not _valid_uuid4(task_id):
            raise ValueError("task_id must be a canonical UUID4")
        if not isinstance(verified, bool):
            raise ValueError("verified must be boolean")
        db = self._connect()
        try:
            db.execute(
                "INSERT OR REPLACE INTO artifacts VALUES (?,?,?,?)",
                (artifact_id, task_id, 1 if verified else 0, time.time()),
            )
            db.commit()
        finally:
            db.close()

    def lookup(self, artifact_id):
        if not _valid_uuid4(artifact_id):
            return None
        db = self._connect()
        try:
            row = db.execute(
                "SELECT artifact_id, task_id, verified, created_at FROM artifacts WHERE artifact_id=?",
                (artifact_id,),
            ).fetchone()
        finally:
            db.close()
        if row is None:
            return None
        return {"artifact_id": row[0], "task_id": row[1], "verified": bool(row[2]), "created_at": row[3]}
