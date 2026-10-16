from fastapi import APIRouter, Depends
from pydantic import BaseModel

import sam
from ..settings import Settings, get_settings

router = APIRouter(tags=["system"])


class Health(BaseModel):
    """Readiness of the local control plane."""

    status: str
    version: str
    network_mode: str


@router.get("/health", response_model=Health, summary="Control-plane readiness")
def get_health(settings: Settings = Depends(get_settings)) -> Health:
    return Health(status="ok", version=sam.__version__, network_mode=settings.network_mode)
