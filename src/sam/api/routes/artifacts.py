"""Verified artifact download, gated on registry + completed-task checks."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from sam.tools.csv_report import folder
from ..dependencies import get_services, require_auth
from ..services import BackendServices

router = APIRouter(prefix="/artifacts", tags=["artifacts"], dependencies=[Depends(require_auth)])

ALLOWED_FILES = ("summary.json", "summary.csv", "report.pdf", "manifest.json")
MEDIA = {"summary.json": "application/json", "summary.csv": "text/csv",
         "report.pdf": "application/pdf", "manifest.json": "application/json"}


@router.get("/{artifact_id}/download", summary="Download a verified artifact file")
def download(artifact_id: str, name: str = Query(...),
             services: BackendServices = Depends(get_services)):
    if name not in ALLOWED_FILES:
        raise HTTPException(status_code=404, detail="Unknown artifact file")
    # Gate: only artifacts from completed, independently verified tasks are servable.
    record = services.artifact_record(artifact_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Unknown or unverified artifact")
    try:
        directory = folder(artifact_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Unknown artifact") from error
    path = directory / name
    if path.is_symlink() or not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact file missing")
    return FileResponse(path, media_type=MEDIA[name], filename=name)
