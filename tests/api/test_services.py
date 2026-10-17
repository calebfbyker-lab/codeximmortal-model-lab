"""Service-layer integration: real store, coordinator, subprocess workers, CSV workflow.

Executes the actual runtime; no fastapi required here.
"""
import os
import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch

from sam.api.services import BackendServices, UnknownOperation


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.previous = Path.cwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.previous)
        source = Path(__file__).resolve().parents[2] / "src"
        self.env = patch.dict(os.environ, {"PYTHONPATH": str(source)})
        self.env.start(); self.addCleanup(self.env.stop)
        self.services = BackendServices(Path.cwd() / "runs/api")

    def csv_task(self, key="one"):
        csv_path = Path("input.csv")
        csv_path.write_text("category,amount\nA,0.10\nA,0.20\nB,-0.05\n", encoding="utf-8")
        input_id = self.services.import_upload(csv_path)
        task = self.services.submit({"operation": "csv_report", "input_id": input_id}, key)
        return task, input_id

    def test_submit_execute_and_verify(self):
        task, _ = self.csv_task()
        final = self.services.run_pending_inline()
        self.assertEqual(final.task_id, task.task_id)
        self.assertEqual(final.state, "completed")
        self.assertTrue(final.result["verification"]["passed"])
        from sam.tools.csv_report import folder
        artifact = final.result["candidate"]["artifact_id"]
        self.assertTrue((folder(artifact) / "report.pdf").is_file())

    def test_unknown_operation_rejected(self):
        with self.assertRaises(UnknownOperation):
            self.services.submit({"operation": "os.system", "input_id": "0" * 64}, "bad")
        self.assertIsNone(self.services.run_pending_inline())

    def test_idempotent_submit(self):
        task, _ = self.csv_task()
        again = self.services.submit({"operation": "csv_report",
                                      "input_id": task.request["input_id"]}, "one")
        self.assertEqual(again.task_id, task.task_id)
        self.services.run_pending_inline()
        self.assertIsNone(self.services.run_pending_inline())

    def test_background_executor_completes_task(self):
        task, _ = self.csv_task()
        self.services.start()
        try:
            deadline = time.monotonic() + 30
            current = None
            while time.monotonic() < deadline:
                current = self.services.get_task(task.task_id)
                if current.state in ("completed", "failed"):
                    break
                time.sleep(0.05)
            self.assertEqual(current.state, "completed")
            self.assertTrue(current.result["verification"]["passed"])
        finally:
            self.services.stop()
        self.assertIsNone(self.services._thread)

    def test_cancel_completed_is_noop(self):
        task, _ = self.csv_task()
        self.services.run_pending_inline()
        after = self.services.request_cancel(task.task_id)
        self.assertEqual(after.state, "completed")

    def test_events_streamed_from_store(self):
        task, _ = self.csv_task()
        self.services.run_pending_inline()
        events = self.services.events(task.task_id)
        self.assertTrue({"task.created", "task.claimed", "task.completed"}
                        <= {event.kind for event in events})


if __name__ == "__main__":
    unittest.main()
