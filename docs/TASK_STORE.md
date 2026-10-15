# SAM SQLite task store — v1

Standalone SAM product component; no CI/AX identifier. Python 3.10+ standard library only.
This package adds files to the existing repository; it does not replace the trainer.

## Install

Copy src/sam/runtime into the existing src/sam package and tests/runtime into tests.
The existing setuptools package discovery includes the runtime package automatically.
No pyproject.toml dependency changes are needed. Run from the repository root:

    python -m unittest discover -s tests/runtime -v

For an uninstalled checkout, set PYTHONPATH=src first. This bundle also works as a
standalone namespace-package test fixture with PYTHONPATH=src.

## API

- create_task(request, idempotency_key=..., max_attempts=3)
- get_task(task_id)
- claim_next(owner, lease_seconds=60)
- heartbeat(task_id, owner, token, lease_seconds=60)
- complete(task_id, owner, token, result)
- fail(task_id, owner, token, error, retry=False)
- request_cancel(task_id)
- acknowledge_cancel(task_id, owner, token)
- reap_expired(retry_safe=False, limit=100)
- list_events(task_id, after_sequence=0, limit=100)
- backup_to(new_destination)

## Transaction and lease contract

Each operation opens/closes its own SQLite connection. Writes use BEGIN IMMEDIATE.
Task transitions and their event records commit together. WAL and synchronous=FULL are
configured; busy timeout defaults to 5 seconds. Storage remains subject to OS/device reliability.
Exhausted busy timeouts propagate sqlite3 errors; the caller decides bounded backoff.

Claims issue an unpredictable token and increment attempt. Heartbeat, completion, failure and
cancellation acknowledgment require the current owner/token and an unexpired lease. Expiry
is exclusive: lease_expires_at <= current time is expired. Heartbeats never shorten leases.
Heartbeats update state but do not append events, avoiding unbounded heartbeat-event volume.

Duplicate creation returns the existing task only when the canonical request and max_attempts
match. The caller owns key scoping. Reuse with different content raises IdempotencyConflict.
Completion/failure are not idempotent retries: after a lost acknowledgment, call get_task and
reconcile the committed state instead of blindly calling complete again.

## Recovery and side effects

The store is NOT an execution sandbox or a process supervisor. Tokens fence database writes;
they cannot prevent a stale worker from writing a file or making an external request.
Coordinator must stop/reconcile prior workers before re-dispatch, and mediate artifact publication.
Default expired-lease recovery fails the task with execution_outcome=unknown. Explicit retry_safe=True
is only appropriate for a dedicated repeat-safe queue after worker termination/reconciliation.
There is no exactly-once execution guarantee and no automatic retry of external side effects.

Queued cancellation immediately becomes cancelled. Running cancellation becomes cancelling and
blocks further completion/heartbeat. After stopping execution, worker/coordinator acknowledges
cancellation with its live token. Expired cancellation becomes logically cancelled during recovery,
but OS process termination remains a separate coordinator duty; unknown outcome is preserved.

## Scope and limits

This is the task persistence layer, not the full runtime. It intentionally omits steps/tool_calls,
approvals, artifacts, gateway authentication, executor isolation, model training and the verifier.
The coordinator calls complete only after required verification; the store does not validate artifacts.
Events have no public mutation API, but a database owner can edit them: not cryptographic attestation.
Lease tokens are internal credentials: do not expose raw Task objects in the public HTTP API.
Requests/results/errors may contain sensitive information; keep large artifacts and secrets out of JSON.
Use a private local directory with OS ACLs. The store does not encrypt the database.

Use local disk, not a shared/network filesystem. Keep system clock synchronized: persisted leases
use epoch time, so significant clock jumps affect expiry. Set deadlines conservatively. WAL-aware
backup uses SQLite's backup API. Never assume copying only the .sqlite3 file captures live WAL data.
User version 0 creates schema v1 transactionally; unsupported versions fail closed. Future migrations
must be explicitly implemented, not handled by deleting the database.

## Validation

2026-10-15: 22 unittest tests passed in the build environment. Tests cover restart persistence,
concurrent thread claims and duplicate creation, idempotency conflicts, lease expiry/fencing,
heartbeat, retry budgets, cancellation, fail-closed recovery, event pagination, schema rejection,
online backup, and injected event-write failure rolling back its task transition.

Not validated: Windows execution, separate-process stress, forced power-loss durability,
malicious filesystem races, OS worker termination, or full runtime integration.
