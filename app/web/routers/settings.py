from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import settings_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/settings")
def show_settings(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse(request, "settings.html", {
        "request": request,
        "default_daily_cap": settings_repo.get(db, "default_daily_cap", "20"),
        "scheduler_interval_minutes": settings_repo.get(db, "scheduler_interval_minutes", "2"),
        "imap_poll_interval_minutes": settings_repo.get(db, "imap_poll_interval_minutes", "5"),
    })

@router.post("/settings")
def update_settings(
    default_daily_cap: str = Form(...), scheduler_interval_minutes: str = Form(...),
    imap_poll_interval_minutes: str = Form(...), db=Depends(get_db),
):
    settings_repo.set(db, "default_daily_cap", default_daily_cap)
    settings_repo.set(db, "scheduler_interval_minutes", scheduler_interval_minutes)
    settings_repo.set(db, "imap_poll_interval_minutes", imap_poll_interval_minutes)
    return RedirectResponse("/settings", status_code=303)
