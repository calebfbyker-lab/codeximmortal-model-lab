"""Windows-specific acceptance: real Job descendants and persisted restart state."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from sam.runtime.coordinator import Coordinator, CoordinatorConfig, HandlerSpec
from sam.runtime.store import TaskStore


def wait_worker(request):
    child = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(120)"])
    Path(request["marker"]).write_text(str(child.pid))
    time.sleep(120)


def quick_worker(request):
    return {"value": 7}


def wait_verifier(value):
    return wait_worker(value["request"])


def good_verifier(value):
    return {"passed": value["candidate"] == {"value": 7}}


def assert_stopped(case, marker):
    case.assertTrue(marker.is_file(), "Worker never reached descendant creation")
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]; k.OpenProcess.restype = w.HANDLE
    k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]; k.WaitForSingleObject.restype = w.DWORD
    k.CloseHandle.argtypes = [w.HANDLE]; k.CloseHandle.restype = w.BOOL
    handle = k.OpenProcess(0x100000, False, int(marker.read_text()))
    if not handle:
        case.assertEqual(ctypes.get_last_error(), 87, "Could not establish descendant termination")
        return
    try:
        case.assertEqual(k.WaitForSingleObject(handle, 0), 0, "Descendant is still active")
    finally:
        k.CloseHandle(handle)


@unittest.skipUnless(sys.platform == "win32", "Target Windows acceptance only")
class WindowsLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = TaskStore(self.root / "tasks.sqlite3", busy_timeout_ms=100)
        env = {"PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2] / "src"), str(Path(__file__).resolve().parent)])}
        self.env = patch.dict(os.environ, env); self.env.start(); self.addCleanup(self.env.stop)
        self.marker = self.root / "child.pid"
        self.task = self.store.create_task({"operation": "acceptance", "marker": str(self.marker)}, idempotency_key="one")
        self.config = CoordinatorConfig(lease_seconds=30, heartbeat_seconds=.2, poll_seconds=.05, timeout_seconds=20, stop_seconds=10)

    def coordinator(self, worker, verifier, retry=False, config=None):
        return Coordinator(self.store, {"acceptance": HandlerSpec("test_windows_lifecycle:" + worker,
            "test_windows_lifecycle:" + verifier, retry)}, self.root / "work", config=config or self.config)

    def cancel_after_marker(self):
        deadline = time.monotonic() + 15
        while not self.marker.exists() and time.monotonic() < deadline:
            time.sleep(.05)
        self.store.request_cancel(self.task.task_id)

    def cancel_stage(self, worker, verifier):
        c = self.coordinator(worker, verifier)
        thread = threading.Thread(target=self.cancel_after_marker); thread.start()
        original = self.store.acknowledge_cancel
        def ack(*args):
            self.assertIsNone(c.active)
            assert_stopped(self, self.marker)
            return original(*args)
        try:
            with patch.object(self.store, "acknowledge_cancel", side_effect=ack):
                self.assertEqual(c.run_once().state, "cancelled")
        finally:
            thread.join(20)
        reopened = TaskStore(self.store.path)
        self.assertEqual(reopened.get_task(self.task.task_id).state, "cancelled")
        self.assertIsNone(self.coordinator(worker, verifier).run_once())

    def test_cancel_execution_then_restart(self):
        self.cancel_stage("wait_worker", "good_verifier")

    def test_cancel_verification_then_restart(self):
        self.cancel_stage("quick_worker", "wait_verifier")

    def test_timeout_kills_descendant_before_retry(self):
        config = CoordinatorConfig(lease_seconds=30, heartbeat_seconds=.2, poll_seconds=.05, timeout_seconds=5, stop_seconds=10)
        c = self.coordinator("wait_worker", "good_verifier", True, config)
        original = self.store.fail
        def fail(*args, **kwargs):
            self.assertIsNone(c.active)
            assert_stopped(self, self.marker)
            return original(*args, **kwargs)
        with patch.object(self.store, "fail", side_effect=fail):
            final = c.run_once()
        self.assertEqual(final.state, "queued")
        self.assertEqual(final.error["code"], "task_timeout")
        self.assertEqual(TaskStore(self.store.path).get_task(self.task.task_id).state, "queued")

    def test_completed_task_not_reexecuted_after_restart(self):
        c = self.coordinator("quick_worker", "good_verifier")
        self.assertEqual(c.run_once().state, "completed")
        restarted = self.coordinator("quick_worker", "good_verifier")
        self.assertIsNone(restarted.run_once())
        self.assertEqual(TaskStore(self.store.path).get_task(self.task.task_id).attempt, 1)


if __name__ == "__main__":
    unittest.main()
