import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from sam.runtime.coordinator import Coordinator, CoordinatorConfig, HandlerSpec
from sam.runtime.contracts import LeaseLost
from sam.runtime.processes import ProcessTree, TerminationError
from sam.runtime.store import TaskStore
from sam.tools.csv_report import import_csv, execute, verify, folder, digest


def slow(request):
    child = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
    Path(request["marker"]).write_text(str(child.pid))
    time.sleep(30)


def delayed(request):
    time.sleep(.6)
    return {"value": 1}


def accept(value):
    time.sleep(.6)
    return {"passed": True}


def reject(value):
    return {"passed": False}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        old = Path.cwd(); os.chdir(self.tmp.name); self.addCleanup(os.chdir, old)
        source = Path(__file__).resolve().parents[2] / "src"
        env = {"PYTHONPATH": os.pathsep.join([str(source), str(Path(__file__).resolve().parent)])}
        self.env = patch.dict(os.environ, env); self.env.start(); self.addCleanup(self.env.stop)
        self.store = TaskStore("tasks.sqlite3", busy_timeout_ms=100)
        self.config = CoordinatorConfig(lease_seconds=1, heartbeat_seconds=.1, poll_seconds=.01, timeout_seconds=4, stop_seconds=2)

    def csv_task(self):
        Path("input.csv").write_text("category,amount\nA,0.10\nA,0.20\nB,-0.05\n")
        request = {"operation": "csv_report", "input_id": import_csv("input.csv")}
        task = self.store.create_task(request, idempotency_key="csv")
        return request, task

    def coordinator(self, worker="delayed", verifier="accept", retry=False, config=None):
        return Coordinator(self.store, {"test": HandlerSpec("test_runtime_workflow:" + worker,
            "test_runtime_workflow:" + verifier, retry)}, "work", config=config or self.config)

    def test_full_csv_sqlite_workflow(self):
        request, task = self.csv_task()
        c = Coordinator(self.store, {"csv_report": HandlerSpec("sam.tools.csv_report:execute",
            "sam.tools.csv_report:verify", True)}, "work", config=self.config)
        result = c.run_once()
        self.assertEqual(result.state, "completed")
        self.assertTrue(result.result["verification"]["passed"])
        summary = json.loads((folder(result.result["candidate"]["artifact_id"]) / "summary.json").read_text())
        self.assertEqual(summary["total"], "0.25")
        self.assertIsNone(c.active)
        self.assertEqual(TaskStore("tasks.sqlite3").get_task(task.task_id).state, "completed")

    def test_tampering_even_with_rehashed_manifest(self):
        request, _ = self.csv_task()
        for name in ("summary.json", "summary.csv", "report.pdf"):
            with self.subTest(name=name):
                candidate = execute(request); directory = folder(candidate["artifact_id"])
                (directory / name).write_bytes(b"incorrect")
                manifest = json.loads((directory / "manifest.json").read_text())
                manifest[name] = digest(b"incorrect")
                (directory / "manifest.json").write_text(json.dumps(manifest))
                self.assertFalse(verify({"request": request, "candidate": candidate})["passed"])

    def test_heartbeat_and_verified_completion(self):
        self.store.create_task({"operation": "test"}, idempotency_key="t")
        with patch.object(self.store, "heartbeat", wraps=self.store.heartbeat) as heartbeat:
            result = self.coordinator().run_once()
        self.assertEqual(result.state, "completed")
        self.assertGreaterEqual(heartbeat.call_count, 8)

    def test_retry_bound_and_verification_failure(self):
        self.store.create_task({"operation": "test"}, idempotency_key="t", max_attempts=2)
        c = self.coordinator(verifier="reject", retry=True)
        self.assertEqual(c.run_once().state, "queued")
        self.assertIsNone(c.active)
        self.assertEqual(c.run_once().state, "failed")

    def test_cancel_after_tree_stop(self):
        task = self.store.create_task({"operation": "test", "marker": str(Path("pid").resolve())}, idempotency_key="t")
        c = self.coordinator(worker="slow")
        def cancel():
            deadline = time.monotonic() + 4
            while not Path("pid").exists() and time.monotonic() < deadline:
                time.sleep(.01)
            self.store.request_cancel(task.task_id)
        thread = threading.Thread(target=cancel); thread.start()
        original = self.store.acknowledge_cancel
        def ack(*args):
            self.assertIsNone(c.active)
            if Path("/proc").exists():
                path = Path("/proc") / Path("pid").read_text() / "stat"
                if path.exists():
                    self.assertIn(path.read_text().rsplit(")", 1)[1].split()[0], ("Z", "X"))
            return original(*args)
        try:
            with patch.object(self.store, "acknowledge_cancel", side_effect=ack):
                self.assertEqual(c.run_once().state, "cancelled")
        finally:
            thread.join(5)

    def test_timeout_before_retry(self):
        self.store.create_task({"operation": "test", "marker": str(Path("pid").resolve())}, idempotency_key="t")
        config = CoordinatorConfig(lease_seconds=1, heartbeat_seconds=.1, poll_seconds=.01, timeout_seconds=.4, stop_seconds=2)
        c = self.coordinator(worker="slow", retry=True, config=config)
        result = c.run_once()
        self.assertEqual(result.state, "queued")
        self.assertEqual(result.error["code"], "task_timeout")
        self.assertIsNone(c.active)

    def test_uncertain_stop_blocks_transition(self):
        task = self.store.create_task({"operation": "test"}, idempotency_key="t")
        c = self.coordinator(retry=True); original = ProcessTree.stop
        def stop(tree, timeout=5):
            original(tree, timeout)
            raise TerminationError("injected")
        with patch.object(ProcessTree, "stop", stop), self.assertRaises(TerminationError):
            c.run_once()
        self.assertEqual(self.store.get_task(task.task_id).state, "running")

    def test_invalid_input_and_formula_labels(self):
        with self.assertRaises(ValueError):
            execute({"operation": "csv_report", "input_id": "../secret"})
        Path("input.csv").write_text("category,amount\n=SUM(A1),1.00\n")
        request = {"operation": "csv_report", "input_id": import_csv("input.csv")}
        candidate = execute(request)
        self.assertTrue(verify({"request": request, "candidate": candidate})["passed"])
        self.assertIn("'=SUM(A1)", (folder(candidate["artifact_id"]) / "summary.csv").read_text())


if __name__ == "__main__":
    unittest.main()
