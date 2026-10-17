"""Verified artifact download from the staging area."""
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from sam.tools.csv_report import folder

router = APIRouter(prefix="/artifacts", tags=["artifacts"])

ALLOWED_FILES = ("summary.json", "summary.csv", "report.pdf", "manifest.json")
MEDIA = {"summary.json": "application/json", "summary.csv": "text/csv",
         "report.pdf": "application/pdf", "manifest.json": "application/json"}


@router.get("/{artifact_id}/download", summary="Download a verified artifact file")
def download(artifact_id: str, name: str = Query(...)):
    if name not in ALLOWED_FILES:
        raise HTTPException(status_code=404, detail="Unknown artifact file")
    try:
        directory = folder(artifact_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="Unknown artifact") from error
    path = directory / name
    if path.is_symlink() or not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact file missing")
    return FileResponse(path, media_type=MEDIA[name], filename=name)
