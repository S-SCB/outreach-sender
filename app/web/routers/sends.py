from datetime import datetime
from fastapi import APIRouter, Depends, Form, Request, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import sends_repo
from app.services import jitter

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

def _truncate_to_minute(dt: datetime) -> datetime:
    """Truncate datetime to minute precision (remove seconds/microseconds)."""
    return dt.replace(second=0, microsecond=0)

@router.get("/sends/{send_id}/edit")
def edit_form(send_id: int, request: Request, db=Depends(get_db)):
    send = sends_repo.get(db, send_id)
    if not send or send["status"] != "scheduled":
        raise HTTPException(status_code=404, detail="Send not found or no longer editable")
    return templates.TemplateResponse(request, "send_edit.html", {
        "request": request, "send": send,
    })

@router.post("/sends/{send_id}/edit")
def submit_edit(
    send_id: int, to_email: str = Form(...), cc_email: str = Form(""),
    bcc_email: str = Form(""), subject: str = Form(...), body_text: str = Form(...),
    scheduled_for: str = Form(...), db=Depends(get_db),
):
    send = sends_repo.get(db, send_id)
    if not send or send["status"] != "scheduled":
        raise HTTPException(status_code=404, detail="Send not found or no longer editable")

    # Parse the submitted time and truncate to minute precision
    submitted_time = _truncate_to_minute(datetime.fromisoformat(scheduled_for))
    existing_time = _truncate_to_minute(datetime.fromisoformat(send["scheduled_for"]))

    # Only apply jitter if the time actually changed
    if submitted_time != existing_time:
        new_time, jitter_minutes = jitter.apply_jitter(submitted_time)
        update_fields = {
            "to_email": to_email, "cc_email": cc_email or None,
            "bcc_email": bcc_email or None, "subject": subject, "body_text": body_text,
            "scheduled_for": new_time.isoformat(), "jitter_applied_minutes": jitter_minutes,
        }
    else:
        # Time unchanged, keep existing scheduled_for and jitter_applied_minutes
        update_fields = {
            "to_email": to_email, "cc_email": cc_email or None,
            "bcc_email": bcc_email or None, "subject": subject, "body_text": body_text,
        }

    sends_repo.update(db, send_id, **update_fields)
    return RedirectResponse("/", status_code=303)

@router.post("/sends/{send_id}/cancel")
def cancel_send(send_id: int, db=Depends(get_db)):
    send = sends_repo.get(db, send_id)
    if not send or send["status"] != "scheduled":
        raise HTTPException(status_code=404, detail="Send not found or no longer editable")
    sends_repo.update(db, send_id, status="skipped")
    return RedirectResponse("/", status_code=303)
