"""Task submission, status, cancellation, and event streaming."""
import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from sam.runtime.contracts import TaskNotFound
from ..dependencies import get_services, require_auth
from ..services import BackendServices, UnknownOperation

router = APIRouter(prefix="/tasks", tags=["tasks"], dependencies=[Depends(require_auth)])

TERMINAL = ("completed", "failed", "cancelled")


class TaskSubmit(BaseModel):
    operation: str
    input_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    idempotency_key: str = Field(min_length=1, max_length=256)


class TaskView(BaseModel):
    task_id: str
    state: str
    attempt: int
    created_at: float
    updated_at: float
    result: dict | None = None
    error: dict | None = None


def view(task) -> TaskView:
    # Never expose lease_owner/lease_token through the HTTP API.
    return TaskView(task_id=task.task_id, state=task.state, attempt=task.attempt,
                    created_at=task.created_at, updated_at=task.updated_at,
                    result=task.result, error=task.error)


@router.post("", response_model=TaskView, status_code=202, summary="Submit a task")
def submit_task(body: TaskSubmit, services: BackendServices = Depends(get_services)):
    try:
        task = services.submit({"operation": body.operation, "input_id": body.input_id},
                                body.idempotency_key)
    except UnknownOperation as error:
        raise HTTPException(status_code=422, detail=f"Unknown operation: {error}") from error
    return view(task)


@router.get("/{task_id}", response_model=TaskView, summary="Task status")
def read_task(task_id: str, services: BackendServices = Depends(get_services)):
    try:
        return view(services.get_task(task_id))
    except TaskNotFound:
        raise HTTPException(status_code=404, detail="Unknown task") from None


@router.post("/{task_id}/cancel", response_model=TaskView, summary="Request cancellation")
def cancel_task(task_id: str, services: BackendServices = Depends(get_services)):
    try:
        return view(services.request_cancel(task_id))
    except TaskNotFound:
        raise HTTPException(status_code=404, detail="Unknown task") from None


@router.get("/{task_id}/events", summary="Stream task events (SSE)")
async def stream_events(task_id: str, request: Request,
                        services: BackendServices = Depends(get_services)):
    try:
        services.get_task(task_id)
    except TaskNotFound:
        raise HTTPException(status_code=404, detail="Unknown task") from None

    # Honor the SSE reconnect cursor so a resumed stream does not replay events.
    cursor = request.headers.get("Last-Event-ID", "")
    last = int(cursor) if cursor.isdigit() and len(cursor) <= 15 else 0

    async def stream():
        while True:
            if await request.is_disconnected():
                return
            for event in services.events(task_id, after_sequence=last):
                last = event.sequence
                payload = json.dumps({"sequence": event.sequence, "kind": event.kind,
                                      "payload": event.payload, "created_at": event.created_at})
                yield f"id: {event.sequence}\nevent: task.event\ndata: {payload}\n\n"
            if services.get_task(task_id).state in TERMINAL:
                yield "event: task.done\ndata: {}\n\n"
                return
            yield ": keep-alive\n\n"
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store"})
