from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..dependencies import require_auth
from ..settings import Settings, get_settings

router = APIRouter(tags=["system"], dependencies=[Depends(require_auth)])


class Operation(BaseModel):
    """A workflow executable through this control plane."""

    name: str
    retry_safe: bool
    execution: Literal["local_worker"]


class InferenceStatus(BaseModel):
    available: bool
    detail: str


class Capabilities(BaseModel):
    operations: list[Operation]
    network_modes: list[str]
    event_streaming: bool
    inference: InferenceStatus


def _inference_status(request: Request) -> InferenceStatus:
    adapter = getattr(request.app.state, "inference", None)
    if adapter is None:
        return InferenceStatus(available=False,
                               detail="No SAM checkpoint configured "
                                      "(set SAM_INFERENCE_CHECKPOINT and SAM_INFERENCE_TOKENIZER).")
    status = adapter.status()
    return InferenceStatus(available=status["available"], detail=status["detail"])


@router.get("/capabilities", response_model=Capabilities, summary="What this control plane can do now")
def get_capabilities(request: Request, settings: Settings = Depends(get_settings)) -> Capabilities:
    return Capabilities(
        operations=[Operation(name="csv_report", retry_safe=True, execution="local_worker")],
        network_modes=["offline"],
        event_streaming=True,
        inference=_inference_status(request),
    )
