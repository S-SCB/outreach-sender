import json
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import threads_repo, sends_repo, inbox_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/threads")
def list_threads(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse(request, "threads_list.html", {
        "request": request, "threads": threads_repo.list_all(db),
    })

def _timeline(db, thread_id):
    events = []
    for s in sends_repo.list_by_thread(db, thread_id):
        events.append({"type": "send", "at": s["sent_at"] or s["scheduled_for"], "row": s})
    for m in inbox_repo.list_by_thread(db, thread_id):
        events.append({"type": "inbox", "at": m["received_at"], "row": m})
    return sorted(events, key=lambda e: e["at"] or "")

def _cadence_days_csv(thread) -> str:
    return ",".join(str(d) for d in json.loads(thread["cadence_days"]))

def _detail_context(request, db, thread, thread_id, error=None):
    return {
        "request": request, "thread": thread,
        "timeline": _timeline(db, thread_id),
        "history": threads_repo.status_history(db, thread_id),
        "cadence_days_csv": _cadence_days_csv(thread),
        "error": error,
    }

@router.get("/threads/{thread_id}")
def thread_detail(thread_id: int, request: Request, db=Depends(get_db)):
    thread = threads_repo.get(db, thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    return templates.TemplateResponse(
        request, "thread_detail.html", _detail_context(request, db, thread, thread_id)
    )

@router.post("/threads/{thread_id}/status")
def update_status(thread_id: int, request: Request, status: str = Form(...),
                   reason: str = Form(""), db=Depends(get_db)):
    thread = threads_repo.get(db, thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    try:
        threads_repo.set_status(db, thread_id, status, changed_by="user",
                                 reason=reason or "manual override",
                                 lock=status in ("replied", "bounced", "completed"))
    except ValueError:
        return templates.TemplateResponse(
            request, "thread_detail.html",
            _detail_context(request, db, thread, thread_id,
                             error=f"Invalid status: {status!r}"),
        )
    return RedirectResponse(f"/threads/{thread_id}", status_code=303)

@router.post("/threads/{thread_id}/cadence")
def update_cadence(thread_id: int, cadence_days: str = Form(...), db=Depends(get_db)):
    thread = threads_repo.get(db, thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    new_cadence = [int(d.strip()) for d in cadence_days.split(",") if d.strip()]
    threads_repo.update_cadence(db, thread_id, new_cadence)
    return RedirectResponse(f"/threads/{thread_id}", status_code=303)
