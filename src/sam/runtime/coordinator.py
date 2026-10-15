"""Claim -> execute -> stop -> verify -> stop -> complete, with leased ownership."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import time
import uuid
from .contracts import LeaseLost, InvalidTransition
from .processes import ProcessTree, TerminationError


class Cancelled(Exception):
    pass


class StageError(Exception):
    pass


@dataclass(frozen=True)
class HandlerSpec:
    execute: str
    verify: str
    retry_safe: bool = False

    def __post_init__(self):
        for value in (self.execute, self.verify):
            if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", value):
                raise ValueError("Expected module:function")
        if not isinstance(self.retry_safe, bool):
            raise ValueError("retry_safe must be boolean")


@dataclass(frozen=True)
class CoordinatorConfig:
    lease_seconds: float = 30
    heartbeat_seconds: float = 5
    poll_seconds: float = .05
    timeout_seconds: float = 300
    stop_seconds: float = 5

    def __post_init__(self):
        values = vars(self).values()
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in values):
            raise ValueError("Invalid timing")
        if self.lease_seconds > 86400 or not self.poll_seconds <= self.heartbeat_seconds < self.lease_seconds / 2:
            raise ValueError("Insufficient heartbeat margin")


class Coordinator:
    def __init__(self, store, registry, workspace, *, config=None):
        self.store, self.registry = store, dict(registry)
        if any(not isinstance(v, HandlerSpec) for v in self.registry.values()):
            raise ValueError("Registry requires HandlerSpec")
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.config = config or CoordinatorConfig()
        self.owner = "coordinator-" + str(uuid.uuid4())
        self.active = None

    def _check(self, task):
        current = self.store.get_task(task.task_id)
        if (current.lease_owner != self.owner or current.lease_token != task.lease_token
            or current.lease_expires_at is None or current.lease_expires_at <= self.store.clock()):
            raise LeaseLost("Task lease lost")
        if current.state == "cancelling":
            raise Cancelled()
        if current.state != "running":
            raise LeaseLost("Task not running")

    def _stage(self, task, handler, value, directory, label, deadline):
        self._check(task)
        output, payload = directory / (label + ".json"), directory / (label + "-input.json")
        encoded = json.dumps({"handler": handler, "input": value, "output": str(output)}, allow_nan=False)
        if len(encoded.encode()) > 262144:
            raise StageError("input_limit")
        payload.write_text(encoded, encoding="utf-8")
        tree = ProcessTree(); self.active = tree
        next_heartbeat = time.monotonic()
        try:
            tree.start(payload)
            while True:
                self._check(task)
                now = time.monotonic()
                if now >= deadline:
                    raise StageError("task_timeout")
                if now >= next_heartbeat:
                    try:
                        self.store.heartbeat(task.task_id, self.owner, task.lease_token, lease_seconds=self.config.lease_seconds)
                    except InvalidTransition:
                        self._check(task); raise
                    next_heartbeat = now + self.config.heartbeat_seconds
                if tree.process.poll() is not None:
                    break
                time.sleep(self.config.poll_seconds)
        finally:
            tree.stop(self.config.stop_seconds)
            self.active = None
        self._check(task)
        if tree.process.returncode != 0 or not output.is_file() or output.stat().st_size > 262144:
            raise StageError("worker_failed")
        message = json.loads(output.read_text(encoding="utf-8"))
        if not isinstance(message, dict) or message.get("ok") is not True or "value" not in message:
            raise StageError("worker_failed")
        return message["value"]

    def _cancel(self, task):
        return self.store.acknowledge_cancel(task.task_id, self.owner, task.lease_token)

    def run_once(self):
        if self.active is not None:
            raise TerminationError("Previous termination unresolved")
        task = self.store.claim_next(self.owner, lease_seconds=self.config.lease_seconds)
        if task is None:
            return None
        spec = None
        try:
            self._check(task)
            operation = task.request.get("operation")
            if not isinstance(operation, str) or operation not in self.registry:
                raise StageError("unregistered_operation")
            spec = self.registry[operation]
            directory = self.workspace / task.task_id / str(task.attempt)
            directory.mkdir(parents=True, exist_ok=False)
            deadline = time.monotonic() + self.config.timeout_seconds
            candidate = self._stage(task, spec.execute, task.request, directory, "execute", deadline)
            report = self._stage(task, spec.verify, {"request": task.request, "candidate": candidate}, directory, "verify", deadline)
            if time.monotonic() >= deadline:
                raise StageError("task_timeout")
            if not isinstance(report, dict) or report.get("passed") is not True:
                raise StageError("verification_failed")
            self._check(task)
            try:
                return self.store.complete(task.task_id, self.owner, task.lease_token,
                    {"candidate": candidate, "verification": report})
            except InvalidTransition:
                self._check(task); raise
        except Cancelled:
            return self._cancel(task)
        except (LeaseLost, TerminationError):
            raise
        except Exception as error:
            if self.active is not None:
                raise TerminationError("Worker stop unresolved") from error
            try:
                self._check(task)
                return self.store.fail(task.task_id, self.owner, task.lease_token,
                    {"code": str(error) if isinstance(error, StageError) else type(error).__name__},
                    retry=bool(spec and spec.retry_safe))
            except InvalidTransition:
                try:
                    self._check(task)
                except Cancelled:
                    return self._cancel(task)
                raise
            except Cancelled:
                return self._cancel(task)
