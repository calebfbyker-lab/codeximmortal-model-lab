"""Service-layer hardening tests: artifact gating, fail-closed coordinator, shutdown.

Executes the real runtime (store, subprocess workers, CSV workflow); no fastapi.
"""
import os
import tempfile
import time
from pathlib import Path
import unittest
from unittest.mock import patch

from sam.api.services import BackendServices
from sam.runtime.processes import TerminationError


class HardeningTests(unittest.TestCase):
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
        return self.services.submit({"operation": "csv_report", "input_id": input_id}, key)

    def test_verified_artifact_registered_and_gated(self):
        task = self.csv_task()
        final = self.services.run_pending_inline()
        self.assertEqual(final.state, "completed")
        artifact_id = final.result["candidate"]["artifact_id"]
        record = self.services.artifact_record(artifact_id)
        self.assertIsNotNone(record)
        self.assertTrue(record["verified"])
        self.assertEqual(record["task_id"], task.task_id)

    def test_unknown_artifact_rejected(self):
        import uuid
        self.assertIsNone(self.services.artifact_record(str(uuid.uuid4())))

    def test_malformed_artifact_id_rejected(self):
        self.assertIsNone(self.services.artifact_record("../../etc/passwd"))
        self.assertIsNone(self.services.artifact_record("not-a-uuid"))
        self.assertIsNone(self.services.artifact_record(""))

    def test_unverified_artifact_rejected(self):
        import uuid
        task = self.csv_task()
        fake_id = str(uuid.uuid4())
        # A registry row marked unverified must not be servable.
        self.services.artifacts.register(fake_id, task.task_id, False)
        self.assertIsNone(self.services.artifact_record(fake_id))

    def test_task_must_be_completed(self):
        task = self.csv_task()  # queued, never executed
        import uuid
        fake_id = str(uuid.uuid4())
        self.services.artifacts.register(fake_id, task.task_id, True)
        # Task is queued, not completed: artifact must not be servable.
        self.assertIsNone(self.services.artifact_record(fake_id))

    def test_coordinator_persisted_across_runs(self):
        self.csv_task()
        self.services.run_pending_inline()
        first = self.services._coordinator
        self.assertIsNotNone(first)
        self.csv_task(key="two")
        self.services.run_pending_inline()
        self.assertIs(self.services._coordinator, first)

    def test_termination_failure_is_fail_closed(self):
        self.csv_task()
        def failing(self):
            raise TerminationError("injected unresolved termination")
        with patch.object(type(self.services), "_execute_once", failing):
            with self.assertRaises(TerminationError):
                self.services.run_pending_inline()
        self.services._coordinator_failed = True  # simulate the loop's fail-closed state
        with self.assertRaises(RuntimeError):
            self.services.run_pending_inline()
        with self.assertRaises(RuntimeError):
            self.services.run_pending_inline()

    def test_stop_reports_executor_state(self):
        self.assertTrue(self.services.stop())  # never started
        task = self.csv_task()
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
        finally:
            self.assertTrue(self.services.stop())
        self.assertIsNone(self.services._thread)

    def test_registry_rejects_malformed_ids(self):
        import uuid
        task_id = str(uuid.uuid4())
        with self.assertRaises(ValueError):
            self.services.artifacts.register("not-a-uuid", task_id, True)
        with self.assertRaises(ValueError):
            self.services.artifacts.register(str(uuid.uuid4()), "not-a-uuid", True)


if __name__ == "__main__":
    unittest.main()
