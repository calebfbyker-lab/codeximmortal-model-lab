"""Application services wiring the control plane to the SAM runtime.

Not a sandbox: handlers run as trusted local workers under the supervised coordinator.
Run the server from the repository root; artifact paths are cwd-relative by design.
"""
import threading
from pathlib import Path

from sam.runtime.coordinator import Coordinator, HandlerSpec
from sam.runtime.processes import TerminationError
from sam.runtime.store import TaskStore
from sam.tools.csv_report import import_csv

from .artifact_registry import ArtifactRegistry

DEFAULT_REGISTRY = {
    "csv_report": HandlerSpec(
        execute="sam.tools.csv_report:execute",
        verify="sam.tools.csv_report:verify",
        retry_safe=True,
    ),
}


class UnknownOperation(ValueError):
    """The submitted operation is not in the trusted registry."""


class BackendServices:
    """Owns the task store, coordinator, artifact registry, and executor thread."""

    def __init__(self, base_dir, registry=None):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.store = TaskStore(self.base_dir / "tasks.sqlite3")
        self.artifacts = ArtifactRegistry(self.base_dir / "artifacts.sqlite3")
        self.registry = dict(registry) if registry is not None else dict(DEFAULT_REGISTRY)
        self.workspace = self.base_dir / "work"
        self._lock = threading.Lock()
        self._thread = None
        self._stop = threading.Event()
        self._coordinator = None
        self._coordinator_failed = False

    def submit(self, request, idempotency_key):
        if not isinstance(request, dict):
            raise ValueError("request must be a dictionary")
        if request.get("operation") not in self.registry:
            raise UnknownOperation(f"{request.get('operation')!r}")
        return self.store.create_task(request, idempotency_key=idempotency_key)

    def get_task(self, task_id):
        return self.store.get_task(task_id)

    def request_cancel(self, task_id):
        return self.store.request_cancel(task_id)

    def events(self, task_id, after_sequence=0):
        return self.store.list_events(task_id, after_sequence=after_sequence)

    def import_upload(self, path):
        """Application-side trusted import; clients never supply host paths."""
        return import_csv(path)

    def artifact_record(self, artifact_id):
        """Verified-artifact lookup, or None. Fails closed on anything unproven."""
        record = self.artifacts.lookup(artifact_id)
        if record is None or not record["verified"]:
            return None
        try:
            task = self.store.get_task(record["task_id"])
        except Exception:
            return None
        if task.state != "completed":
            return None
        return record

    def _execute_once(self):
        # Single persistent coordinator; a termination failure is NOT auto-recovered.
        if self._coordinator_failed:
            raise RuntimeError(
                "Coordinator previously failed with unresolved worker termination; "
                "manual intervention is required before restart.")
        if self._coordinator is None:
            self._coordinator = Coordinator(self.store, self.registry, self.workspace)
        return self._coordinator.run_once()

    def run_pending_inline(self):
        with self._lock:
            task = self._execute_once()
        if task is not None and task.state == "completed":
            self._register_verified(task)
        return task

    def _register_verified(self, task):
        result = task.result or {}
        verification = result.get("verification") or {}
        candidate = result.get("candidate") or {}
        artifact_id = candidate.get("artifact_id")
        if verification.get("passed") is True and isinstance(artifact_id, str):
            self.artifacts.register(artifact_id, task.task_id, True)

    def start(self):
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="sam-executor", daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            if self._coordinator_failed:
                return
            try:
                self.store.reap_expired()
                if self.run_pending_inline() is None:
                    self._stop.wait(0.2)
            except TerminationError:
                # Unresolved worker termination: stop claiming new work (fail closed).
                with self._lock:
                    self._coordinator_failed = True
                return
            except Exception:
                self._stop.wait(1.0)

    def stop(self) -> bool:
        """Request shutdown and report whether the executor thread actually stopped."""
        self._stop.set()
        if self._thread is None:
            return True
        self._thread.join(timeout=15)
        stopped = not self._thread.is_alive()
        if stopped:
            self._thread = None
        return stopped
