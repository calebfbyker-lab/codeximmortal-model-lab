from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..settings import Settings, get_settings

router = APIRouter(tags=["system"])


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


@router.get("/capabilities", response_model=Capabilities, summary="What this control plane can do now")
def get_capabilities(settings: Settings = Depends(get_settings)) -> Capabilities:
    return Capabilities(
        # No workflow is executable through the API yet; csv_report still runs only via the CLI demo.
        operations=[],
        network_modes=["offline"],
        event_streaming=False,
        inference=InferenceStatus(
            available=False,
            detail="SAM inference is not connected to this control plane yet.",
        ),
    )
