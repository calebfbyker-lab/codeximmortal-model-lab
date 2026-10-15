import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from sam.runtime.store import TaskStore
from sam.runtime.contracts import (IdempotencyConflict, LeaseLost,
                                   InvalidTransition, TaskNotFound)


class Clock:
    def __init__(self):
        self.now = 1000.0
    def __call__(self):
        return self.now


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "tasks.sqlite3"
        self.clock = Clock()
        self.store = TaskStore(self.path, clock=self.clock)

    def create(self, key="key", **kwargs):
        return self.store.create_task({"prompt": "Create a PDF"}, idempotency_key=key, **kwargs)

    def claim(self, **kwargs):
        self.create(**kwargs)
        return self.store.claim_next("worker", lease_seconds=10)

    def test_create_persist_and_events(self):
        task = self.create()
        reopened = TaskStore(self.path, clock=self.clock)
        self.assertEqual(reopened.get_task(task.task_id), task)
        self.assertEqual([e.kind for e in reopened.list_events(task.task_id)], ["task.created"])

    def test_idempotency(self):
        self.assertEqual(self.create().task_id, self.create().task_id)
        with self.assertRaises(IdempotencyConflict):
            self.store.create_task({"prompt": "different"}, idempotency_key="key")
        with self.assertRaises(IdempotencyConflict):
            self.create(max_attempts=4)

    def test_concurrent_single_claim(self):
        task = self.create()
        barrier = threading.Barrier(8)
        def claim(_):
            barrier.wait()
            return self.store.claim_next("worker-" + str(_))
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(claim, range(8)))
        self.assertEqual(sum(c is not None for c in claims), 1)
        self.assertEqual(self.store.get_task(task.task_id).attempt, 1)

    def test_concurrent_create_idempotent(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(lambda _: self.create().task_id, range(20)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(self.store.list_events(ids[0])), 1)

    def test_complete(self):
        task = self.claim()
        done = self.store.complete(task.task_id, "worker", task.lease_token, {"artifact_id": "a"})
        self.assertEqual(done.state, "completed")
        self.assertEqual(done.result, {"artifact_id": "a"})
        self.assertIsNone(done.lease_token)
        with self.assertRaises(LeaseLost):
            self.store.complete(task.task_id, "worker", task.lease_token, {})

    def test_stale_owner_and_token(self):
        task = self.claim()
        with self.assertRaises(LeaseLost):
            self.store.complete(task.task_id, "other", task.lease_token, {})
        with self.assertRaises(LeaseLost):
            self.store.complete(task.task_id, "worker", "wrong", {})

    def test_heartbeat_and_expiry_boundary(self):
        task = self.claim()
        self.clock.now += 5
        renewed = self.store.heartbeat(task.task_id, "worker", task.lease_token, lease_seconds=20)
        self.assertEqual(renewed.lease_expires_at, 1025)
        self.clock.now = 1025
        with self.assertRaises(LeaseLost):
            self.store.heartbeat(task.task_id, "worker", task.lease_token)
        with self.assertRaises(LeaseLost):
            self.store.complete(task.task_id, "worker", task.lease_token, {})

    def test_heartbeat_never_shortens_lease(self):
        task = self.claim()
        renewed = self.store.heartbeat(task.task_id, "worker", task.lease_token, lease_seconds=1)
        self.assertEqual(renewed.lease_expires_at, task.lease_expires_at)

    def test_recovery_fails_closed(self):
        task = self.claim()
        self.clock.now += 10
        self.assertEqual(self.store.reap_expired(), [task.task_id])
        failed = self.store.get_task(task.task_id)
        self.assertEqual(failed.state, "failed")
        self.assertEqual(failed.error["execution_outcome"], "unknown")
        self.assertIsNone(self.store.claim_next("other"))

    def test_safe_recovery_fences_old_worker(self):
        old = self.claim()
        self.clock.now += 11
        self.store.reap_expired(retry_safe=True)
        new = self.store.claim_next("worker", lease_seconds=10)
        self.assertNotEqual(new.lease_token, old.lease_token)
        self.assertEqual(new.attempt, 2)
        with self.assertRaises(LeaseLost):
            self.store.complete(old.task_id, "worker", old.lease_token, {})

    def test_max_attempts(self):
        task = self.claim(max_attempts=1)
        failed = self.store.fail(task.task_id, "worker", task.lease_token, {"code": "broken"}, retry=True)
        self.assertEqual(failed.state, "failed")
        self.assertIsNone(self.store.claim_next("other"))

    def test_expired_max_attempts(self):
        task = self.claim(max_attempts=1)
        self.clock.now += 11
        self.store.reap_expired(retry_safe=True)
        self.assertEqual(self.store.get_task(task.task_id).state, "failed")

    def test_explicit_retry(self):
        task = self.claim()
        queued = self.store.fail(task.task_id, "worker", task.lease_token, {"code": "transient"}, retry=True)
        self.assertEqual(queued.state, "queued")
        next_task = self.store.claim_next("other")
        self.assertEqual(next_task.attempt, 2)

    def test_queued_cancel_is_idempotent(self):
        task = self.create()
        self.assertEqual(self.store.request_cancel(task.task_id).state, "cancelled")
        self.store.request_cancel(task.task_id)
        self.assertEqual(len(self.store.list_events(task.task_id)), 2)
        self.assertIsNone(self.store.claim_next("worker"))

    def test_running_cancel_prevents_completion(self):
        task = self.claim()
        self.assertEqual(self.store.request_cancel(task.task_id).state, "cancelling")
        with self.assertRaises(InvalidTransition):
            self.store.complete(task.task_id, "worker", task.lease_token, {})
        with self.assertRaises(InvalidTransition):
            self.store.heartbeat(task.task_id, "worker", task.lease_token)
        done = self.store.acknowledge_cancel(task.task_id, "worker", task.lease_token)
        self.assertEqual(done.state, "cancelled")

    def test_cancel_without_request_rejected(self):
        task = self.claim()
        with self.assertRaises(InvalidTransition):
            self.store.acknowledge_cancel(task.task_id, "worker", task.lease_token)

    def test_expired_cancel_is_not_requeued(self):
        task = self.claim()
        self.store.request_cancel(task.task_id)
        self.clock.now += 11
        self.store.reap_expired(retry_safe=True)
        self.assertEqual(self.store.get_task(task.task_id).state, "cancelled")

    def test_pagination(self):
        task = self.claim()
        events = self.store.list_events(task.task_id, limit=1)
        tail = self.store.list_events(task.task_id, after_sequence=events[0].sequence)
        self.assertEqual([e.kind for e in tail], ["task.claimed"])

    def test_invalid_payload_and_bounds(self):
        for data in ({"x": float("nan")}, {"x": "a" * 1_048_576}):
            with self.assertRaises(ValueError):
                self.store.create_task(data, idempotency_key="invalid")
        with self.assertRaises(ValueError):
            self.store.claim_next("worker", lease_seconds=0)
        with self.assertRaises(ValueError):
            self.create(max_attempts=True)
        with self.assertRaises(TaskNotFound):
            self.store.get_task("missing")

    def test_transaction_rolls_back_event_failure(self):
        task = self.create()
        db = sqlite3.connect(self.path)
        db.execute("""CREATE TRIGGER reject_claim BEFORE INSERT ON events
                      WHEN NEW.kind='task.claimed'
                      BEGIN SELECT RAISE(ABORT, 'injected'); END""")
        db.close()
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.claim_next("worker")
        self.assertEqual(self.store.get_task(task.task_id).state, "queued")
        self.assertEqual(self.store.get_task(task.task_id).attempt, 0)

    def test_schema_rejects_future_version(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA user_version=99")
        db.close()
        with self.assertRaises(RuntimeError):
            TaskStore(self.path)

    def test_backup(self):
        task = self.create()
        destination = self.path.parent / "backup.sqlite3"
        self.store.backup_to(destination)
        backup = TaskStore(destination)
        self.assertEqual(backup.get_task(task.task_id).request, task.request)
        with self.assertRaises(ValueError):
            self.store.backup_to(destination)


if __name__ == "__main__":
    unittest.main()
