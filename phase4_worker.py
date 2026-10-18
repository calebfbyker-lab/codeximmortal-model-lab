"""Outbound-only, CSV-only SAM home worker.

Run from an installed SAM checkout.

Credentials:
    SAM_AUTH_TOKEN=<gateway bearer token>

Safety:
- Persists claims before execution.
- Never claims another task while an unresolved journal exists.
- Retries network operations only.
- Retains the process lock after uncertain execution or delivery.
- Does not automatically recover interrupted subprocess execution.
"""

import argparse
import base64
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import random
import signal
import stat
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


LOG = logging.getLogger("sam.home_worker")

MAX_INPUT = 1_048_576
MAX_ARTIFACT = 2_097_152
MAX_TOTAL_ARTIFACTS = 5_242_880
MAX_RESPONSE = 2_000_000
MAX_JOURNAL = 8_000_000

ARTIFACT_NAMES = (
    "summary.json",
    "summary.csv",
    "report.pdf",
    "manifest.json",
)

TERMINAL = {"completed", "failed", "cancelled"}
JOURNAL_STATES = {
    "claimed",
    "task_created",
    "executing",
    "result_ready",
    "acknowledged",
}

LEASE_MARGIN = 20.0


class Fatal(RuntimeError):
    """Stop claiming work; manual reconciliation may be required."""


class NetworkFailure(RuntimeError):
    """A transport failure or retryable gateway response."""


class LeaseConflict(Fatal):
    """Gateway rejected the lease or delivery outcome is ambiguous."""


def canonical_uuid4(value):
    if not isinstance(value, str):
        raise Fatal("Task ID must be a string")
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise Fatal("Invalid task UUID") from exc
    if str(parsed) != value or parsed.version != 4:
        raise Fatal("Task UUID must be canonical UUID4")
    return value


def finite_deadline(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Fatal("Lease deadline must be numeric")
    deadline = float(value)
    if not math.isfinite(deadline):
        raise Fatal("Lease deadline must be finite")
    return deadline


def bounded_base64(value, limit):
    max_encoded = 4 * ((limit + 2) // 3)
    if not isinstance(value, str) or len(value) > max_encoded:
        raise Fatal("Encoded payload exceeds limit")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, UnicodeError) as exc:
        raise Fatal("Invalid base64 payload") from exc
    if not raw or len(raw) > limit:
        raise Fatal("Decoded payload has invalid size")
    return raw


def checked_read(path, limit):
    """Reject nonregular files and symlinks; bound reads.

    The worker state must also be protected from other local users.
    Filesystem checks are not a sandbox against a malicious same-user process.
    """
    path = Path(path)
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode):
        raise Fatal("Expected a regular file")
    if metadata.st_size > limit:
        raise Fatal("File exceeds size limit")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise Fatal("File exceeds size limit")
    return data


def validate_state_directory(path):
    path = Path(os.path.abspath(os.path.expanduser(str(path))))

    # Check before resolving so symlink components are not silently hidden.
    for component in (*reversed(path.parents), path):
        if component.is_symlink():
            raise Fatal("State directory contains a symlink")

    path.mkdir(parents=True, exist_ok=True, mode=0o700)

    if os.name == "posix":
        metadata = path.stat()
        if metadata.st_uid != os.getuid():
            raise Fatal("State directory is not owned by this user")
        if stat.S_IMODE(metadata.st_mode) & 0o077:
            raise Fatal("State directory must have mode 0700")

    return path


def atomic_json(path, value):
    serialized = json.dumps(
        value, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    if len(serialized) > MAX_JOURNAL:
        raise Fatal("Journal exceeds limit")

    descriptor, temporary = tempfile.mkstemp(
        prefix=".journal-", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

        # Persist the directory entry where directory fsync is supported.
        if os.name == "posix":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def validate_claim(claim):
    if not isinstance(claim, dict) or claim.get("claimed") is not True:
        raise Fatal("Invalid claim response")

    task_id = canonical_uuid4(claim.get("task_id"))
    if claim.get("operation") != "csv_report":
        raise Fatal("Unsupported operation")

    token = claim.get("lease_token")
    if not isinstance(token, str) or not 16 <= len(token) <= 128:
        raise Fatal("Invalid lease token")

    deadline = finite_deadline(claim.get("lease_expires_at"))
    if deadline <= time.time() + LEASE_MARGIN:
        raise Fatal("Insufficient lease time")

    raw = bounded_base64(claim.get("csv_base64"), MAX_INPUT)
    return {
        "version": 1,
        "state": "claimed",
        "task_id": task_id,
        "operation": "csv_report",
        "lease_token": token,
        "expires_at": deadline,
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "input_base64": base64.b64encode(raw).decode("ascii"),
    }


def validate_journal(record):
    if not isinstance(record, dict) or record.get("version") != 1:
        raise Fatal("Unsupported journal")
    if record.get("state") not in JOURNAL_STATES:
        raise Fatal("Invalid journal state")

    canonical_uuid4(record.get("task_id"))
    if record.get("operation") != "csv_report":
        raise Fatal("Invalid journal operation")

    token = record.get("lease_token")
    if not isinstance(token, str) or not 16 <= len(token) <= 128:
        raise Fatal("Invalid journal lease token")
    finite_deadline(record.get("expires_at"))

    raw = bounded_base64(record.get("input_base64"), MAX_INPUT)
    if hashlib.sha256(raw).hexdigest() != record.get("input_sha256"):
        raise Fatal("Journal input digest mismatch")

    if record["state"] in {"task_created", "executing"}:
        canonical_uuid4(record.get("local_task_id"))

    if record["state"] in {"result_ready", "acknowledged"}:
        kind = record.get("delivery_kind")
        body = record.get("delivery_body")
        if kind not in {"result", "fail"} or not isinstance(body, dict):
            raise Fatal("Invalid delivery envelope")
        if body.get("lease_token") != token:
            raise Fatal("Delivery lease mismatch")

        if kind == "result":
            result = body.get("result")
            artifacts = body.get("artifacts_base64")
            if (
                not isinstance(result, dict)
                or not isinstance(result.get("verification"), dict)
                or result["verification"].get("passed") is not True
            ):
                raise Fatal("Unverified result in journal")
            if (
                not isinstance(artifacts, dict)
                or set(artifacts) != set(ARTIFACT_NAMES)
            ):
                raise Fatal("Invalid artifact set")
            total = sum(
                len(bounded_base64(value, MAX_ARTIFACT))
                for value in artifacts.values()
            )
            if total > MAX_TOTAL_ARTIFACTS:
                raise Fatal("Artifact total exceeds limit")
        elif not isinstance(body.get("error"), dict):
            raise Fatal("Invalid failure envelope")

    return record


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Gateway:
    def __init__(self, origin, token, allow_loopback=False):
        parsed = urllib.parse.urlsplit(origin)
        loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}

        if (
            not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise Fatal("Gateway must be an origin without credentials")

        if parsed.scheme != "https" and not (
            allow_loopback and parsed.scheme == "http" and loopback
        ):
            raise Fatal("HTTPS is required")

        if not token or not token.strip():
            raise Fatal("SAM_AUTH_TOKEN is required")

        self.origin = origin.rstrip("/")
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())

    def post(self, path, body, deadline=None):
        timeout = 15.0
        if deadline is not None:
            remaining = deadline - time.time() - 5.0
            if remaining <= 0:
                raise LeaseConflict("Lease deadline reached")
            timeout = min(timeout, remaining)

        request = urllib.request.Request(
            self.origin + path,
            data=json.dumps(body, allow_nan=False).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
        )

        try:
            with self.opener.open(request, timeout=timeout) as response:
                payload = response.read(MAX_RESPONSE + 1)
                if len(payload) > MAX_RESPONSE:
                    raise Fatal("Gateway response exceeds limit")
        except urllib.error.HTTPError as exc:
            if exc.code == 409:
                raise LeaseConflict(
                    "Lease rejected; delivery may already have succeeded"
                ) from None
            if exc.code == 429 or 500 <= exc.code < 600:
                raise NetworkFailure(
                    "Retryable gateway response"
                ) from None
            raise Fatal(
                f"Gateway rejected request: HTTP {exc.code}"
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # This handler covers transport operations only.
            raise NetworkFailure("Gateway transport failure") from exc

        try:
            result = json.loads(payload)
        except (ValueError, UnicodeError) as exc:
            raise Fatal("Gateway returned invalid JSON") from exc
        if not isinstance(result, dict):
            raise Fatal("Gateway returned a nonobject response")
        return result


class Worker:
    def __init__(self, gateway, state, stop, worker_id):
        self.gateway = gateway
        self.state = state
        self.stop = stop
        self.worker_id = worker_id
        self.journal = state / "active.json"

    def save(self, record):
        validate_journal(record)
        atomic_json(self.journal, record)

    def load(self):
        payload = checked_read(self.journal, MAX_JOURNAL)
        try:
            record = json.loads(payload)
        except (ValueError, UnicodeError) as exc:
            raise Fatal("Unreadable journal") from exc
        return validate_journal(record)

    def prepare_local_task(self, record, services):
        descriptor, filename = tempfile.mkstemp(
            prefix="input-", suffix=".csv", dir=self.state
        )
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(
                    bounded_base64(record["input_base64"], MAX_INPUT)
                )
            input_id = services.import_upload(filename)
        finally:
            os.unlink(filename)

        if input_id != record["input_sha256"]:
            raise Fatal("Runtime import digest mismatch")

        request = {"operation": "csv_report", "input_id": input_id}
        task = services.submit(
            request,
            "remote:" + record["task_id"] + ":" + input_id,
        )
        record["local_task_id"] = task.task_id
        record["state"] = "task_created"
        self.save(record)
        return task

    def execute(self, record):
        from sam.api.services import BackendServices

        # Each remote task gets its own local queue.
        services = BackendServices(
            self.state / "tasks" / record["task_id"]
        )

        task = self.prepare_local_task(record, services)
        record["state"] = "executing"
        self.save(record)

        abort_reason = None
        stopped = False
        services.start()
        try:
            while True:
                task = services.get_task(task.task_id)

                if task.state in TERMINAL:
                    break

                # Existing BackendServices stops its executor after an
                # unresolved termination failure. Fail closed here too.
                if services._coordinator_failed:
                    raise Fatal(
                        "Runtime reported unresolved worker termination"
                    )

                if (
                    self.stop.is_set()
                    or time.time() >= record["expires_at"] - LEASE_MARGIN
                ):
                    services.request_cancel(task.task_id)
                    abort_reason = "Interrupted or lease deadline near"
                    break

                self.stop.wait(0.2)
        finally:
            stopped = services.stop()

        if not stopped:
            raise Fatal(
                "Runtime executor did not stop; inspect worker processes"
            )
        if services._coordinator_failed:
            raise Fatal("Unresolved worker termination")
        if abort_reason:
            raise Fatal(abort_reason)

        task = services.get_task(task.task_id)
        result = task.result or {}

        if (
            task.state != "completed"
            or result.get("verification", {}).get("passed") is not True
        ):
            kind = "fail"
            body = {
                "lease_token": record["lease_token"],
                "error": {"code": "local_execution_or_verification_failed"},
            }
        else:
            candidate = result.get("candidate", {})
            artifact_id = candidate.get("artifact_id")
            if services.artifact_record(artifact_id) is None:
                raise Fatal("Artifact registry rejected completion")

            from sam.tools.csv_report import folder

            directory = folder(artifact_id)
            artifacts = {}
            total = 0

            for name in ARTIFACT_NAMES:
                raw = checked_read(directory / name, MAX_ARTIFACT)
                total += len(raw)
                if total > MAX_TOTAL_ARTIFACTS:
                    raise Fatal("Artifact total exceeds gateway cap")
                artifacts[name] = base64.b64encode(raw).decode("ascii")

            kind = "result"
            body = {
                "lease_token": record["lease_token"],
                "result": result,
                "artifacts_base64": artifacts,
            }

        record["delivery_kind"] = kind
        record["delivery_body"] = body
        record["state"] = "result_ready"
        self.save(record)

    def deliver(self, record):
        delay = 2.0
        while not self.stop.is_set():
            if time.time() >= record["expires_at"] - 5.0:
                raise LeaseConflict(
                    "Result retained locally after lease expiry"
                )

            try:
                response = self.gateway.post(
                    "/worker/"
                    + record["delivery_kind"]
                    + "/"
                    + record["task_id"],
                    record["delivery_body"],
                    deadline=record["expires_at"],
                )
            except NetworkFailure:
                remaining = record["expires_at"] - time.time() - 5.0
                if remaining <= 0:
                    raise LeaseConflict("Delivery deadline reached")
                self.stop.wait(
                    min(delay + random.uniform(0, 1), remaining)
                )
                delay = min(delay * 2, 30)
                continue

            if response.get("stored") is not True:
                raise Fatal("Gateway did not acknowledge storage")

            record["state"] = "acknowledged"
            self.save(record)
            self.journal.unlink()
            return

        # Do not turn a pending upload into an apparently clean exit.
        raise Fatal("Shutdown with a pending delivery")

    def run_one(self):
        if self.journal.exists() or self.journal.is_symlink():
            record = self.load()
            if record["state"] == "acknowledged":
                self.journal.unlink()
                return

            if record["state"] != "result_ready":
                raise Fatal(
                    "Interrupted local execution requires manual "
                    "reconciliation; refusing to claim more work"
                )

            self.deliver(record)
            return

        claim = self.gateway.post(
            "/worker/claim", {"worker_id": self.worker_id}
        )

        if claim.get("claimed") is False:
            return
        record = validate_claim(claim)

        # This write must succeed before local execution starts.
        self.save(record)
        self.execute(record)
        self.deliver(record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--gateway", default="https://sam-gateway.onrender.com"
    )
    parser.add_argument("--state", default="runs/home-worker")
    parser.add_argument("--worker-id", default="home-worker")
    parser.add_argument("--poll", type=float, default=30.0)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--allow-loopback", action="store_true")
    args = parser.parse_args()

    if not math.isfinite(args.poll) or args.poll < 5:
        parser.error("--poll must be finite and at least 5 seconds")
    if not 1 <= len(args.worker_id) <= 64:
        parser.error("--worker-id must contain 1-64 characters")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())

    lock = None
    clean_exit = False

    try:
        state = validate_state_directory(args.state)
        gateway = Gateway(
            args.gateway,
            os.environ.get("SAM_AUTH_TOKEN", ""),
            args.allow_loopback,
        )

        lock = state / "worker.lock"
        try:
            descriptor = os.open(
                lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
        except FileExistsError:
            raise Fatal(
                "Worker lock exists; inspect the previous process "
                "and active journal before removing it"
            ) from None

        with os.fdopen(descriptor, "w") as stream:
            stream.write(str(os.getpid()))

        # CSV artifact storage uses cwd-relative paths.
        os.chdir(state)
        worker = Worker(gateway, state, stop, args.worker_id)

        delay = 2.0
        while not stop.is_set():
            try:
                worker.run_one()
                delay = 2.0
            except NetworkFailure:
                if args.once:
                    raise Fatal("Gateway unavailable in single-shot mode")
                stop.wait(delay + random.uniform(0, 1))
                delay = min(delay * 2, 60)
                continue

            if args.once:
                break
            stop.wait(args.poll + random.uniform(0, 2))

        clean_exit = True
        return 0

    except Fatal as exc:
        LOG.error("%s", exc)
        return 1
    except Exception as exc:
        # Avoid logging payloads, credentials, or arbitrary exception text.
        LOG.error(
            "Unexpected local failure (%s); inspect local state",
            type(exc).__name__,
        )
        return 1
    finally:
        if lock is not None and clean_exit:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
