"""SAM public gateway (Phase 3): internet-facing task queue for the home worker.

Public API mirrors the local control plane's contract (submit/status/artifacts);
workers claim queued tasks and post results with a lease token. Fails closed:
the app refuses to start without SAM_AUTH_TOKEN — it is on the public internet.
"""
import base64
import hmac
import os
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .store import TaskStore, valid_uuid4

GATEWAY_VERSION = "0.1.0"
ALLOWED_OPERATIONS = ("csv_report",)
ALLOWED_ARTIFACTS = ("summary.json", "summary.csv", "report.pdf", "manifest.json")
MEDIA_TYPES = {"summary.json": "application/json", "summary.csv": "text/csv",
               "report.pdf": "application/pdf", "manifest.json": "application/json"}
MAX_INPUT_BYTES = 1_048_576
MAX_ARTIFACT_BYTES = 2_097_152
MAX_TOTAL_ARTIFACT_BYTES = 5_242_880
LEASE_SECONDS = 120.0
MAX_ATTEMPTS = 3

_bearer = HTTPBearer(auto_error=False)
router = APIRouter(prefix="/api/v1", tags=["public"])
worker_router = APIRouter(prefix="/worker", tags=["worker"])


def verify_token(expected, provided) -> bool:
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def require_auth(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    token = os.environ.get("SAM_AUTH_TOKEN", "").strip()
    provided = credentials.credentials if credentials is not None else None
    if not verify_token(token, provided):
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token.")
    return "token"


def get_store(request: Request) -> TaskStore:
    return request.app.state.store


def decode_b64(value: str, cap: int) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception as error:
        raise ValueError("payload is not valid base64") from error
    if len(raw) > cap:
        raise ValueError(f"payload exceeds {cap} byte cap")
    return raw


class TaskSubmit(BaseModel):
    operation: str
    csv_base64: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1, max_length=256)


class TaskView(BaseModel):
    task_id: str
    state: str
    attempt: int
    result: dict | None = None
    error: dict | None = None
    created_at: float
    updated_at: float


class ClaimRequest(BaseModel):
    worker_id: str = Field(min_length=1, max_length=64)


class ResultSubmit(BaseModel):
    lease_token: str = Field(min_length=16, max_length=128)
    result: dict
    artifacts_base64: dict[str, str] = {}


class FailSubmit(BaseModel):
    lease_token: str = Field(min_length=16, max_length=128)
    error: dict


def view(row: dict) -> TaskView:
    import json
    return TaskView(task_id=row["task_id"], state=row["state"], attempt=row["attempt"],
                    result=json.loads(row["result_json"]) if row.get("result_json") else None,
                    error=json.loads(row["error_json"]) if row.get("error_json") else None,
                    created_at=row["created_at"], updated_at=row["updated_at"])


@router.get("/health", summary="Readiness probe (public)")
def health():
    return {"status": "ok", "service": "sam-gateway", "version": GATEWAY_VERSION}


@router.post("/tasks", status_code=202, summary="Submit a task for the home worker",
             dependencies=[Depends(require_auth)])
def submit_task(body: TaskSubmit, store: TaskStore = Depends(get_store)):
    if body.operation not in ALLOWED_OPERATIONS:
        raise HTTPException(status_code=422,
                             detail=f"Unknown operation; allowed: {ALLOWED_OPERATIONS}")
    try:
        decode_b64(body.csv_base64, MAX_INPUT_BYTES)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=f"Rejected: {error}") from error
    task_id, created = store.submit(body.operation, body.csv_base64, body.idempotency_key)
    row = store.get(task_id)
    return {"task_id": row["task_id"], "state": row["state"],
            "created": created, "created_at": row["created_at"]}


@router.get("/tasks/{task_id}", response_model=TaskView, summary="Task status",
            dependencies=[Depends(require_auth)])
def read_task(task_id: str, store: TaskStore = Depends(get_store)):
    row = store.get(task_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown task")
    return view(row)


@router.get("/tasks/{task_id}/artifacts/{name}", summary="Download a result artifact",
            dependencies=[Depends(require_auth)])
def download(task_id: str, name: str, store: TaskStore = Depends(get_store)):
    if name not in ALLOWED_ARTIFACTS:
        raise HTTPException(status_code=404, detail="Unknown artifact file")
    row = store.get(task_id)
    if row is None or row["state"] != "completed":
        # Fail closed: artifacts exist only for completed tasks.
        raise HTTPException(status_code=404, detail="Artifact not available")
    content_b64 = store.get_artifact(task_id, name)
    if content_b64 is None:
        raise HTTPException(status_code=404, detail="Artifact not available")
    return Response(content=base64.b64decode(content_b64), media_type=MEDIA_TYPES[name],
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@worker_router.post("/claim", summary="Claim one queued task (worker)",
                    dependencies=[Depends(require_auth)])
def claim(body: ClaimRequest, store: TaskStore = Depends(get_store)):
    row = store.claim(LEASE_SECONDS, MAX_ATTEMPTS)
    if row is None:
        return {"claimed": False}
    return {"claimed": True, "task_id": row["task_id"], "operation": row["operation"],
            "csv_base64": row["input_b64"], "attempt": row["attempt"],
            "lease_token": row["lease_token"], "lease_expires_at": row["lease_expires_at"]}


@worker_router.post("/result/{task_id}", summary="Post a verified result (worker)",
                    dependencies=[Depends(require_auth)])
def post_result(task_id: str, body: ResultSubmit, store: TaskStore = Depends(get_store)):
    total, decoded = 0, {}
    for name, content in body.artifacts_base64.items():
        if name not in ALLOWED_ARTIFACTS:
            raise HTTPException(status_code=422, detail=f"Artifact {name!r} not allowed")
        try:
            raw = decode_b64(content, MAX_ARTIFACT_BYTES)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=f"Rejected {name}: {error}") from error
        total += len(raw)
        if total > MAX_TOTAL_ARTIFACT_BYTES:
            raise HTTPException(status_code=413, detail="Artifact payload too large")
        decoded[name] = content
    if not store.complete(task_id, body.lease_token, body.result, decoded):
        raise HTTPException(status_code=409,
                            detail="Task not claimable (unknown, expired lease, or wrong token)")
    return {"stored": True}


@worker_router.post("/fail/{task_id}", summary="Post a failure (worker)",
                    dependencies=[Depends(require_auth)])
def post_failure(task_id: str, body: FailSubmit, store: TaskStore = Depends(get_store)):
    if not store.fail(task_id, body.lease_token, body.error):
        raise HTTPException(status_code=409,
                            detail="Task not claimable (unknown, expired lease, or wrong token)")
    return {"stored": True}


def create_app() -> FastAPI:
    token = os.environ.get("SAM_AUTH_TOKEN", "").strip()
    if not token:
        raise RuntimeError("SAM_AUTH_TOKEN must be set; the gateway refuses"
                           " to start unauthenticated on the public internet.")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.store = TaskStore.from_env()
        yield

    app = FastAPI(
        title="SAM gateway",
        version=GATEWAY_VERSION,
        description=("Public task gateway for the Sovereign Agent Model. Queues CSV tasks for"
                     " the home worker agent, which claims and executes them locally under SAM's"
                     " supervised, independently verified runtime, then posts results back."),
        lifespan=lifespan)
    app.include_router(router)
    app.include_router(worker_router)
    return app


app = create_app()
