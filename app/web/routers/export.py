from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse, FileResponse
from pathlib import Path
from app.web.deps import get_db
from app.config import get_settings
from app.services import export as export_service

router = APIRouter()

@router.post("/export")
def create_export(db=Depends(get_db)):
    settings = get_settings()
    export_service.write_export(db, settings.exports_dir)
    return RedirectResponse("/", status_code=303)

@router.get("/export/{filename}")
def download_export(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    settings = get_settings()
    path = Path(settings.exports_dir) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(path)
