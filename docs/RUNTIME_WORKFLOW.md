# Experimental supervised CSV artifact runtime

Recreated combined revision, not a byte-for-byte copy of the earlier ZIPs. Standalone SAM
product; no CI/AX identifier. Existing SQLite store and trainer are unchanged.

## Install and run

    python -m pip install -e .
    python -m pip install -r requirements-artifacts.txt
    python examples/run_csv_report.py
    python -m unittest discover -s tests/runtime -p test_runtime_workflow.py -v

An uninstalled checkout may set PYTHONPATH=src. The demo uses a dedicated queue database.
The application must run from a trusted working directory. Import selected CSVs through the
application-only import_csv function; tasks receive SHA-256 IDs, never host paths.

## Behavior

Coordinator claims one task, renews its lease in execution and verification, stops managed
process trees before transitions, and requires verifier passed=True before completion.
Only locally registered handlers execute. Retry is enabled only by trusted HandlerSpec and
bounded by max_attempts. Lost leases and uncertain termination do not permit requeue/ack.
Verifier runs in a different process and independently computes integer cents; worker uses
Decimal. CSV, JSON, PDF text and hashes are checked against the original input.

CSV must have exactly category,amount. Maximum 1 MiB, 20000 rows, 200 categories; category
labels are 1..40 printable ASCII characters. Decimal amounts have at most 12 integer and
2 fractional digits; NaN, exponents and currency inference are rejected. One unit per input.
Formula-like labels are apostrophe-prefixed in the CSV display export. No XLSX is generated.
Output artifacts remain in runs/artifacts/staging/<uuid>; publication is not implemented.

## Limits

Trusted processes only: no VM, filesystem sandbox, network restriction, or resource quotas.
POSIX process-group containment requires handlers not to escape the group. Hard coordinator
crashes can leave POSIX workers alive: reconcile before recovery. Windows Job backend is
implemented but untested and uses CPython Popen._handle. Failed setup has no unsafe fallback.
One run_once at a time per instance. Timeouts are not hard real-time; allow lease slack for
SQLite waits and process startup/cleanup. No automatic recovery of orphaned OS workers.
Inputs/results use local JSON files capped at 256 KiB; artifacts are passed by compact refs.
No protection against malicious same-user filesystem races; use private directories and ACLs.
PDF text checks are not visual layout validation, malware scanning or accessibility checks.
Dependency ranges are not a lockfile. Retention, disk quotas, download endpoints and immutable
artifact publication are future work. This is not model learning or general assistant competence.

## Executed evidence (2026-10-15)

8 combined tests passed on Linux: full SQLite claim -> execution -> PDF -> verification ->
completion, heartbeat across both stages, cancellation after descendant stop, timeout/retry,
retry bounds, tampering despite updated hashes, formula encoding and uncertain termination.
A separate demo completed with total 50.00. The test store matched committed Git blob
060c35295727bb618591c5154838ed1894a8dc76. Earlier 17/20-test suites were not reused or claimed.
Windows/macOS, coordinator hard-crash containment, and production deployment are unverified.
