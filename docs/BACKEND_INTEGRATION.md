# SAM backend integration — development status

Standalone SAM product component; no CI/AX identifier. Loopback use only.

## What exists

- `BackendServices` (`src/sam/api/services.py`): owns the task store, the trusted
  operation registry (`csv_report`), and a background executor thread; a fresh
  `Coordinator` per claim avoids unresolved-termination deadlocks after crashes.
- HTTP routes under `/api/v1`:
  - `POST /tasks` (202, validated operation + input_id + idempotency key, rejects unknown operations with 422)
  - `GET /tasks/{id}` and `POST /tasks/{id}/cancel` — sanitized views; lease tokens are never exposed
  - `GET /tasks/{id}/events` — SSE from the durable store with keep-alive and `task.done`
  - `POST /uploads` — bounded (1 MiB) CSV import returning a SHA-256 input_id
  - `GET /artifacts/{id}/download?name=...` — whitelist-served verified files from staging
- App lifespan starts/stops the executor; expired leases are reaped fail-closed.
- `capabilities` now reports `csv_report` as registered and `event_streaming: true`.

## Executed evidence (2026-10-17, build environment)

6 service-layer tests passed against the real store, real subprocess workers, and the
real CSV/PDF workflow: submit→execute→verify, unknown-operation rejection, idempotent
submit, background-executor completion, cancel-of-completed no-op, and event streaming.
HTTP route tests and the full upload→task→download loop require fastapi and were NOT
executed here; the acceptance gate installs the api extra and now requires
`test_submit_execute_and_verify` and `test_full_http_loop` with zero skips.

## Limitations

- Trusted handlers only; no sandbox, network broker, or inference wiring.
- Execution is single-threaded per process (one coordinator at a time); no horizontal scale.
- Artifacts are cwd-relative (`runs/`): run the server from the repository root.
- Task views sanitize lease fields; do not serialize raw `Task` objects into responses.
- `python-multipart` added to the api extra for multipart uploads.
- No authentication beyond loopback + explicit-origin CORS; local single-user shell only.
