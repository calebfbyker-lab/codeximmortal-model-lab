"""Focused tests for the corrected Phase 4 worker (no SAM runtime required)."""
import base64
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
import uuid

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "phase4_worker", HERE / "phase4_worker.py")
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)

CSV = base64.b64encode(b"category,amount\nA,1.00\n").decode()


def make_claim(**overrides):
    claim = {
        "claimed": True,
        "task_id": str(uuid.uuid4()),
        "operation": "csv_report",
        "lease_token": "t" * 32,
        "lease_expires_at": time.time() + 300,
        "csv_base64": CSV,
    }
    claim.update(overrides)
    return claim


class ClaimTests(unittest.TestCase):
    def test_valid_claim(self):
        record = w.validate_claim(make_claim())
        self.assertEqual(record["state"], "claimed")
        self.assertEqual(record["input_sha256"],
                         __import__("hashlib").sha256(base64.b64decode(CSV)).hexdigest())

    def test_unsupported_operation(self):
        with self.assertRaises(w.Fatal):
            w.validate_claim(make_claim(operation="shell"))

    def test_noncanonical_uuid(self):
        with self.assertRaises(w.Fatal):
            w.validate_claim(make_claim(task_id="0" * 32))
        parsed = str(uuid.uuid4())
        with self.assertRaises(w.Fatal):
            w.validate_claim(make_claim(task_id=parsed.upper()))

    def test_short_lease(self):
        with self.assertRaises(w.Fatal):
            w.validate_claim(make_claim(lease_expires_at=time.time() + 10))

    def test_bad_base64(self):
        with self.assertRaises(w.Fatal):
            w.validate_claim(make_claim(csv_base64="!!!!"))

    def test_oversized_input(self):
        with self.assertRaises(w.Fatal):
            w.validate_claim(make_claim(csv_base64=base64.b64encode(b"x" * 1_048_577).decode()))


class GatewayTests(unittest.TestCase):
    def test_https_required(self):
        with self.assertRaises(w.Fatal):
            w.Gateway("http://example.com", "token")
        with self.assertRaises(w.Fatal):
            w.Gateway("http://127.0.0.1:8000", "token")

    def test_loopback_development_opt_in(self):
        w.Gateway("http://127.0.0.1:8000", "token", True)

    def test_credentials_in_origin_rejected(self):
        with self.assertRaises(w.Fatal):
            w.Gateway("https://user:pass@example.com", "token")

    def test_missing_token_rejected(self):
        with self.assertRaises(w.Fatal):
            w.Gateway("https://sam-gateway.onrender.com", " ")

    def test_redirect_handler_blocks_redirects(self):
        self.assertIsNone(
            w.NoRedirect().redirect_request(None, None, 302, "", {}, "https://attacker/"))


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "active.json"

    def record(self, state, **extra):
        record = w.validate_claim(make_claim())
        record.update(extra)
        record["state"] = state
        return record

    def test_claim_roundtrip(self):
        w.atomic_json(self.path, self.record("claimed"))
        loaded = w.validate_journal(json.loads(self.path.read_text()))
        self.assertEqual(loaded["state"], "claimed")

    def test_digest_mismatch_rejected(self):
        record = self.record("claimed")
        record["input_sha256"] = "0" * 64
        w.atomic_json(self.path, record)
        with self.assertRaises(w.Fatal):
            w.validate_journal(json.loads(self.path.read_text()))

    def test_unverified_result_rejected(self):
        record = self.record(
            "result_ready",
            delivery_kind="result",
            delivery_body={
                "lease_token": "t" * 32,
                "result": {"verification": {"passed": False}},
                "artifacts_base64": {name: base64.b64encode(b"x").decode()
                                    for name in w.ARTIFACT_NAMES},
            },
        )
        with self.assertRaises(w.Fatal):
            w.validate_journal(record)

    def test_fail_envelope_roundtrip(self):
        record = self.record(
            "result_ready",
            delivery_kind="fail",
            delivery_body={"lease_token": "t" * 32,
                           "error": {"code": "local_execution_or_verification_failed"}},
        )
        w.atomic_json(self.path, record)
        loaded = w.validate_journal(json.loads(self.path.read_text()))
        self.assertEqual(loaded["delivery_kind"], "fail")

    def test_missing_local_task_id_rejected(self):
        with self.assertRaises(w.Fatal):
            w.validate_journal(self.record("executing"))

    def test_symlink_journal_rejected(self):
        target = Path(self.tmp.name) / "real.json"
        target.write_text("{}")
        self.path.symlink_to(target)
        with self.assertRaises(w.Fatal):
            w.checked_read(self.path, w.MAX_JOURNAL)

    def test_worker_refuses_unresolved_journal(self):
        class FakeGateway:
            def post(self, *args, **kwargs):
                raise AssertionError("must not claim with unresolved journal")

        state = Path(self.tmp.name)
        worker = w.Worker(FakeGateway(), state, w.threading.Event(), "w")
        w.atomic_json(self.path, self.record("executing",
                                             local_task_id=str(uuid.uuid4())))
        with self.assertRaises(w.Fatal):
            worker.run_one()


if __name__ == "__main__":
    unittest.main()
