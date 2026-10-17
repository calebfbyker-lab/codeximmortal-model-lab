"""Application services wiring the control plane to the SAM runtime.

Not a sandbox: handlers run as trusted local workers under the supervised coordinator.
Run the server from the repository root; artifact paths are cwd-relative by design.
"""
import threading
from pathlib import Path

from sam.runtime.coordinator import Coordinator, HandlerSpec
from sam.runtime.store import TaskStore
from sam.tools.csv_report import import_csv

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
    """Owns the task store, the coordinator, and the background executor thread."""

    def __init__(self, base_dir, registry=None):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.store = TaskStore(self.base_dir / "tasks.sqlite3")
        self.registry = dict(registry) if registry is not None else dict(DEFAULT_REGISTRY)
        self.workspace = self.base_dir / "work"
        self._lock = threading.Lock()
        self._thread = None
        self._stop = threading.Event()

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

    def run_pending_inline(self):
        # A fresh Coordinator per call avoids the unresolved-termination deadlock
        # after a crash; the store remains the ownership fence either way.
        with self._lock:
            return Coordinator(self.store, self.registry, self.workspace).run_once()

    def start(self):
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="sam-executor", daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                # Fail-closed recovery of expired leases; healthy tasks keep renewed leases.
                self.store.reap_expired()
                if self.run_pending_inline() is None:
                    self._stop.wait(0.2)
            except Exception:
                # Task-level failures are already recorded in the store; retry the queue shortly.
                self._stop.wait(1.0)

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=15)
            self._thread = None
