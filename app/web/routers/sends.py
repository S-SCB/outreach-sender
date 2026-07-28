from datetime import datetime
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import sends_repo
from app.services import jitter

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/sends/{send_id}/edit")
def edit_form(send_id: int, request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("send_edit.html", {
        "request": request, "send": sends_repo.get(db, send_id),
    })

@router.post("/sends/{send_id}/edit")
def submit_edit(
    send_id: int, to_email: str = Form(...), cc_email: str = Form(""),
    bcc_email: str = Form(""), subject: str = Form(...), body_text: str = Form(...),
    scheduled_for: str = Form(...), db=Depends(get_db),
):
    new_time, jitter_minutes = jitter.apply_jitter(datetime.fromisoformat(scheduled_for))
    sends_repo.update(
        db, send_id, to_email=to_email, cc_email=cc_email or None,
        bcc_email=bcc_email or None, subject=subject, body_text=body_text,
        scheduled_for=new_time.isoformat(), jitter_applied_minutes=jitter_minutes,
    )
    return RedirectResponse("/", status_code=303)

@router.post("/sends/{send_id}/cancel")
def cancel_send(send_id: int, db=Depends(get_db)):
    sends_repo.update(db, send_id, status="skipped")
    return RedirectResponse("/", status_code=303)
