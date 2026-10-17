# SAM backend hardening — development status

Standalone SAM product component; no CI/AX identifier. Loopback use only.

## What exists

- **Bearer-token authentication** (`src/sam/api/auth.py`, `dependencies.py`):
  constant-time token comparison; when `SAM_AUTH_TOKEN` is set, every route except
  `GET /health` requires `Authorization: Bearer <token>` (401 on failure). When unset,
  unauthenticated access is permitted ONLY under the `local` profile (loopback-only).
  Non-local profiles refuse to start without a token — no automatic public exposure.
- **Artifact verification gating** (`artifact_registry.py`, `services.py`,
  `routes/artifacts.py`): an artifact is downloadable only when (a) it is registered
  in the artifact registry by a completed task whose independent verifier passed, and
  (b) the task remains in the completed state. Malformed, unregistered, unverified, or
  task-detached artifacts return 404 even when a file exists on disk (fail closed).
- **Fail-closed coordinator** (`services.py`): a single persistent coordinator; an
  unresolved worker termination (`TerminationError`) marks it failed and blocks all
  further execution until manual intervention. The background executor loop stops
  rather than silently continuing.
- **Honest shutdown** (`services.py`, `app.py`): `stop()` reports whether the executor
  thread actually terminated; the app logs an error (does not pretend success) when
  the join times out.
- **SSE reconnect cursor** (`routes/tasks.py`): `Last-Event-ID` is honored, so a
  resumed stream continues from the last delivered event instead of replaying.
- **Deployment profiles** (`settings.py`): `local` (default) and `hybrid-worker`
  (reserved; requires token). No profile exposes the app publicly by itself.

## Executed evidence (2026-10-17, build environment)

13 tests passed: 4 pure token-verification tests plus 9 service-layer hardening tests
against the real store, subprocess workers, and CSV workflow — verified-artifact
registration and gating, unknown/malformed/unverified/task-detached artifact rejection,
coordinator persistence across runs, fail-closed behavior after injected termination,
honest stop reporting, and registry ID validation. HTTP route tests (7) require
fastapi and were NOT executed here; the acceptance gate runs them.

## Limitations

- Single shared secret; NOT multi-user authorization, roles, or session revocation.
- No TLS termination, rate limiting, brute-force throttling, or CSRF (no cookies used).
- Token rotation requires a restart; no secret store integration.
- The hybrid-worker profile is a validated setting only — the Render gateway and
  outbound worker agent are not yet implemented.
- Health is intentionally public (readiness probe); it exposes version and network mode only.
- Auth tests that set SAM_AUTH_TOKEN clear the settings cache; test isolation depends
  on pytest fixture ordering within a single process.

## Runbook

    # Generate a token:
    python -c "import secrets; print(secrets.token_urlsafe(32))"
    # Start authenticated:
    $env:SAM_AUTH_TOKEN = "<generated>"; py -3.11 examples/run_api.py
