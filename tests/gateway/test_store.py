"""Gateway store tests: stdlib only (sqlite), executed anywhere."""
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("GATEWAY_DB_PATH", "unused")  # direct paths used below
from gateway.store import TaskStore, valid_uuid4


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = TaskStore("sqlite", str(Path(self.tmp.name) / "gateway.sqlite3"))

    def test_submit_is_idempotent(self):
        first, created1 = self.store.submit("csv_report", "YQ==", "key-1")
        second, created2 = self.store.submit("csv_report", "YQ==", "key-1")
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(first, second)
        self.assertTrue(valid_uuid4(first))

    def test_claim_lease_and_complete(self):
        task_id, _ = self.store.submit("csv_report", "YQ==", "key-2")
        row = self.store.claim(lease_seconds=60, max_attempts=3)
        self.assertIsNotNone(row)
        self.assertEqual(row["task_id"], task_id)
        self.assertEqual(row["state"], "leased")
        self.assertEqual(row["attempt"], 1)
        self.assertTrue(row["lease_token"])
        # No other tasks: second claim is empty.
        self.assertIsNone(self.store.claim(60, 3))
        ok = self.store.complete(task_id, row["lease_token"],
                                 {"verification": {"passed": True}},
                                 {"report.pdf": "JVBERjE="})
        self.assertTrue(ok)
        final = self.store.get(task_id)
        self.assertEqual(final["state"], "completed")
        self.assertEqual(self.store.get_artifact(task_id, "report.pdf"), "JVBERjE=")

    def test_complete_rejects_wrong_lease_token(self):
        task_id, _ = self.store.submit("csv_report", "YQ==", "key-3")
        row = self.store.claim(60, 3)
        self.assertFalse(self.store.complete(task_id, "wrong-token-0123456789", {}, {}))
        self.assertEqual(self.store.get(task_id)["state"], "leased")

    def test_fail_path(self):
        task_id, _ = self.store.submit("csv_report", "YQ==", "key-4")
        row = self.store.claim(60, 3)
        self.assertTrue(self.store.fail(task_id, row["lease_token"], {"code": "boom"}))
        final = self.store.get(task_id)
        self.assertEqual(final["state"], "failed")
        self.assertEqual(json.loads(final["error_json"])["code"], "boom")

    def test_expired_lease_requeues_then_fails(self):
        task_id, _ = self.store.submit("csv_report", "YQ==", "key-5")
        for expected_attempt in (1, 2, 3):
            row = self.store.claim(lease_seconds=-1, max_attempts=3)  # instantly expired
            self.assertIsNotNone(row)
            self.assertEqual(row["attempt"], expected_attempt)
            self._run_raw(f"UPDATE tasks SET lease_expires_at = -1 WHERE task_id = '{task_id}'")
        # attempt reached 3: expiry now fails the task instead of requeueing.
        self.store.claim(lease_seconds=-1, max_attempts=3)
        final = self.store.get(task_id)
        self.assertEqual(final["state"], "failed")
        self.assertEqual(json.loads(final["error_json"])["code"], "lease_expired")

    def test_malformed_task_id_rejected(self):
        self.assertIsNone(self.store.get("../../etc/passwd"))
        self.assertIsNone(self.store.get("not-a-uuid"))
        self.assertIsNone(self.store.get(""))

    def _run_raw(self, sql):
        import sqlite3
        conn = sqlite3.connect(self.store.target)
        conn.execute(sql)
        conn.commit()
        conn.close()


if __name__ == "__main__":
    unittest.main()
