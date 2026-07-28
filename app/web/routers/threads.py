from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import threads_repo, sends_repo, inbox_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/threads")
def list_threads(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("threads_list.html", {
        "request": request, "threads": threads_repo.list_all(db),
    })

def _timeline(db, thread_id):
    events = []
    for s in sends_repo.list_by_thread(db, thread_id):
        events.append({"type": "send", "at": s["sent_at"] or s["scheduled_for"], "row": s})
    for m in inbox_repo.list_by_thread(db, thread_id):
        events.append({"type": "inbox", "at": m["received_at"], "row": m})
    return sorted(events, key=lambda e: e["at"] or "")

@router.get("/threads/{thread_id}")
def thread_detail(thread_id: int, request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("thread_detail.html", {
        "request": request, "thread": threads_repo.get(db, thread_id),
        "timeline": _timeline(db, thread_id),
        "history": threads_repo.status_history(db, thread_id),
    })

@router.post("/threads/{thread_id}/status")
def update_status(thread_id: int, status: str = Form(...), reason: str = Form(""), db=Depends(get_db)):
    threads_repo.set_status(db, thread_id, status, changed_by="user",
                             reason=reason or "manual override",
                             lock=status in ("replied", "bounced", "completed"))
    return RedirectResponse(f"/threads/{thread_id}", status_code=303)

@router.post("/threads/{thread_id}/cadence")
def update_cadence(thread_id: int, cadence_days: str = Form(...), db=Depends(get_db)):
    new_cadence = [int(d.strip()) for d in cadence_days.split(",") if d.strip()]
    threads_repo.update_cadence(db, thread_id, new_cadence)
    return RedirectResponse(f"/threads/{thread_id}", status_code=303)
