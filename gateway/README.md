# SAM gateway (Phase 3)

Public, internet-facing task queue that fronts the home SAM worker agent.
The frontend (or any authenticated client) submits a CSV task here; the worker
on your machine claims it, executes it under SAM's supervised, independently
verified runtime, and posts the result + artifacts back. The gateway stores
state in Postgres (Render) or SQLite (local dev). Standalone SAM component; no
CI/AX identifier.

## Endpoints (bearer token required except /health)

| Method | Path | Purpose |
|---|---|---|
| GET | /api/v1/health | Public readiness probe |
| POST | /api/v1/tasks | Submit {operation, csv_base64, idempotency_key}; 202 |
| GET | /api/v1/tasks/{id} | Status (never exposes lease tokens) |
| GET | /api/v1/tasks/{id}/artifacts/{name} | Download artifact; only for completed tasks |
| POST | /worker/claim | Worker claims one queued task (lease token, 120 s) |
| POST | /worker/result/{id} | Worker posts result + base64 artifacts |
| POST | /worker/fail/{id} | Worker posts failure |

Lease semantics: an expired lease requeues the task; after 3 attempts the task
fails permanently. Idempotency: identical idempotency_key returns the same task.
Caps: CSV input 1 MiB; each artifact 2 MiB; artifacts total 5 MiB.

## Environment

- `SAM_AUTH_TOKEN` (required) — shared bearer token; the app refuses to start without it.
- `DATABASE_URL` (Render) — internal Postgres connection string; falls back to
  `GATEWAY_DB_PATH` or `/tmp/sam-gateway.sqlite3` locally.

## Render deployment

Web service from the repo root: build `pip install -r gateway/requirements.txt`,
start `uvicorn gateway.app:app --host 0.0.0.0 --port $PORT`, health check
`/api/v1/health`. Attach a Render Postgres instance so `DATABASE_URL` is set.

## Limitations (honest)

- Single shared token for frontend and worker; no per-client identities or revocation.
- No SSE on the gateway; clients poll task status.
- No automatic task timeout while leased beyond lease expiry (120 s) and 3 attempts.
- Free Postgres expires 30 days after creation; free web services spin down after
  15 idle minutes and share 750 instance-hours/workspace/month.
- Artifacts live in the database, capped at 5 MiB per task; larger outputs need
  object storage (not built).
