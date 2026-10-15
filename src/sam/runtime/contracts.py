from dataclasses import dataclass
from typing import Any


class StoreError(Exception):
    """Base task-store error."""


class TaskNotFound(StoreError):
    pass


class IdempotencyConflict(StoreError):
    pass


class LeaseLost(StoreError):
    pass


class InvalidTransition(StoreError):
    pass


@dataclass(frozen=True)
class Task:
    task_id: str
    request: dict[str, Any]
    state: str
    attempt: int
    max_attempts: int
    created_at: float
    updated_at: float
    lease_owner: str | None
    lease_token: str | None
    lease_expires_at: float | None
    result: Any
    error: Any


@dataclass(frozen=True)
class Event:
    sequence: int
    task_id: str
    kind: str
    payload: dict[str, Any]
    created_at: float
