# SAM API shell — development status

Standalone SAM product component; no CI/AX identifier. Development shell only; loopback use only.

## What exists

- FastAPI application factory (`src/sam/api/app.py`) with explicit-origin CORS.
- `GET /api/v1/health` and `GET /api/v1/capabilities` under the `/api/v1` prefix.
- Settings from `SAM_NETWORK_MODE` / `SAM_ALLOWED_ORIGINS`; this shell supports `offline` only.
- OpenAPI schema at `/openapi.json` for frontend client generation (`npm run generate:api`).

## What does not exist yet

No task submission, conversations, uploads, artifact routes, SSE, inference wiring, or network
broker. `capabilities` intentionally reports `operations: []`, `event_streaming: false`, and
`inference.available: false`. Setting `SAM_NETWORK_MODE` to an unimplemented mode fails closed.

## Run

    python -m pip install -e ".[api]"
    python examples/run_api.py
    # or: uvicorn sam.api.app:app --host 127.0.0.1 --port 8765

Serves http://127.0.0.1:8765 with interactive docs at /docs (local use only).
Then from `frontend/`: `npm run generate:api` exports `openapi.json` and runs orval.

## Tests

    python -m pytest tests/api -v    # requires ".[api]"; httpx is included for TestClient

Executed 2026-10-16 (build environment): 5 settings tests passed (pydantic only). The HTTP shell
tests require fastapi and were NOT executed in that environment (not installed, no network);
they run on the target machine or the Windows acceptance gate, which now installs the api
extra, runs an api-shell health check, and requires the api shell tests with zero skips.

## Security notes

- Bind loopback only; do not expose the dev server to networks.
- CORS uses explicit origins (default: the Vite dev origin). CORS is not authentication; the
  session/auth design is still pending and must precede any non-loopback exposure.
