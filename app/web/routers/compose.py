from datetime import datetime
from typing import List
from fastapi import APIRouter, Depends, Form, Request, UploadFile, File
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import accounts_repo, threads_repo, sends_repo, attachments_repo
from app.services import caps, jitter
from app.services.sanitize import clean_html
from app.config import get_settings
from app.storage import files as file_storage

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/compose")
def compose_form(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse(request, "compose.html", {
        "request": request,
        "accounts": accounts_repo.list_active(db),
        "threads": threads_repo.list_by_status(db, "active"),
        "error": None,
    })

@router.post("/compose")
def submit_compose(
    request: Request,
    to_email: str = Form(...), cc_email: str = Form(""), bcc_email: str = Form(""),
    from_account: str = Form(...), subject: str = Form(...), body_text: str = Form(...),
    body_html: str = Form(""), mode: str = Form(...), scheduled_for: str = Form(""),
    thread_id: str = Form(""), attachments: List[UploadFile] = File(default=[]),
    db=Depends(get_db),
):
    cap_result = caps.check(db, from_account)
    if cap_result["hard_blocked"]:
        return templates.TemplateResponse(request, "compose.html", {
            "request": request, "accounts": accounts_repo.list_active(db),
            "threads": threads_repo.list_by_status(db, "active"),
            "error": f"Daily cap ({cap_result['cap']}) reached for {from_account}; hard block is on.",
        })

    if mode == "send_now":
        final_scheduled_for = datetime.now().isoformat()
        jitter_minutes = 0
    else:
        try:
            base_time = datetime.fromisoformat(scheduled_for)
        except ValueError:
            return templates.TemplateResponse(request, "compose.html", {
                "request": request, "accounts": accounts_repo.list_active(db),
                "threads": threads_repo.list_by_status(db, "active"),
                "error": "Please choose a valid date/time to schedule for.",
            })
        jittered, jitter_minutes = jitter.apply_jitter(base_time)
        final_scheduled_for = jittered.isoformat()

    cleaned_html = clean_html(body_html) if body_html else None
    send_id = sends_repo.create(
        db, to_email=to_email, cc_email=cc_email or None, bcc_email=bcc_email or None,
        from_account=from_account, subject=subject, body_text=body_text,
        body_html=cleaned_html, thread_id=int(thread_id) if thread_id else None,
        scheduled_for=final_scheduled_for, jitter_applied_minutes=jitter_minutes,
        status="scheduled",
    )

    settings = get_settings()
    for upload in attachments:
        if not upload.filename:
            continue
        content = upload.file.read()
        rel_path = file_storage.save(settings.attachments_dir, "send", send_id, upload.filename, content)
        attachments_repo.create(
            db, owner_type="send", owner_id=send_id, filename=upload.filename,
            content_type=upload.content_type, size_bytes=len(content), stored_path=rel_path,
        )

    return RedirectResponse("/", status_code=303)
