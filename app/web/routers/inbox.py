import sqlite3
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.templating import Jinja2Templates
from fastapi.responses import FileResponse
from app.web.deps import get_db
from app.db import inbox_repo, attachments_repo
from app.config import get_settings
from app.storage import files

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/inbox")
def unified_inbox(request: Request, db=Depends(get_db)):
    messages = inbox_repo.list_all(db)
    attachments_by_message = {
        m["id"]: attachments_repo.list_for(db, "inbox_message", m["id"]) for m in messages
    }
    return templates.TemplateResponse(request, "inbox.html", {
        "request": request, "messages": messages,
        "attachments_by_message": attachments_by_message,
    })

@router.get("/attachments/{attachment_id}/download")
def download_attachment(attachment_id: int, db=Depends(get_db)):
    row = db.execute("SELECT * FROM attachments WHERE id = ?", (attachment_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    settings = get_settings()
    path = files.resolve_path(settings.attachments_dir, row["stored_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(path, filename=row["filename"], media_type=row["content_type"])
