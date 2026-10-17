"""Controlled CSV upload import."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel

from ..dependencies import get_services, require_auth
from ..services import BackendServices

router = APIRouter(prefix="/uploads", tags=["uploads"], dependencies=[Depends(require_auth)])

MAX_BYTES = 1_048_576


class UploadResult(BaseModel):
    input_id: str


@router.post("", response_model=UploadResult, status_code=201, summary="Import a CSV upload")
def upload(file: UploadFile, services: BackendServices = Depends(get_services)):
    target = services.base_dir / "uploads" / (str(uuid.uuid4()) + ".csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        written = 0
        with target.open("wb") as sink:
            while chunk := file.file.read(65536):
                written += len(chunk)
                if written > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="Upload exceeds 1 MiB")
                sink.write(chunk)
        try:
            key = services.import_upload(target)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=f"Rejected: {error}") from error
    finally:
        target.unlink(missing_ok=True)
    return UploadResult(input_id=key)
