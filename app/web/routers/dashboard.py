from pathlib import Path
from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.config import get_settings
from app.services import cadence, domain_stats
from app.db import sends_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

def _list_exports(exports_dir: str) -> list[str]:
    directory = Path(exports_dir)
    if not directory.exists():
        return []
    return sorted((p.name for p in directory.glob("*.md")), reverse=True)

@router.get("/")
def dashboard(request: Request, db=Depends(get_db)):
    settings = get_settings()
    return templates.TemplateResponse(request, "dashboard.html", {
        "request": request,
        "due_today": cadence.due_today(db),
        "due_this_week": cadence.due_this_week(db),
        "needs_manual_followup": cadence.needs_manual_followup(db),
        "stats": domain_stats.summary(db),
        "scheduled": sends_repo.list_scheduled(db),
        "exports": _list_exports(settings.exports_dir),
    })
