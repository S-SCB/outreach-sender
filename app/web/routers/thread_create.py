from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Form, Request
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

@router.get("/threads/new")
def new_thread_form(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse(request, "thread_new.html", {
        "request": request, "accounts": accounts_repo.list_active(db),
    })

@router.post("/threads/new")
async def create_thread(request: Request, db=Depends(get_db)):
    form = await request.form()
    cadence_days = [int(d.strip()) for d in form["cadence_days"].split(",") if d.strip()]

    if form.get("follow_up_mode") == "write_now":
        for day in cadence_days:
            subject = form.get(f"followup_subject_{day}")
            body = form.get(f"followup_body_{day}")
            if not subject or not body:
                return templates.TemplateResponse(request, "thread_new.html", {
                    "request": request, "accounts": accounts_repo.list_active(db),
                    "error": f"Please provide a subject and body for every follow-up day "
                             f"in your cadence (day {day} is missing).",
                })

    cap_result = caps.check(db, form["from_account"])
    if cap_result["hard_blocked"]:
        return templates.TemplateResponse(request, "thread_new.html", {
            "request": request, "accounts": accounts_repo.list_active(db),
            "error": f"Daily cap ({cap_result['cap']}) reached for {form['from_account']}; hard block is on.",
        })

    thread_id = threads_repo.create(
        db, to_email=form["to_email"], from_account=form["from_account"],
        cadence_days=cadence_days, company=form.get("company") or None,
        contact_label=form.get("contact_label") or None,
        cc_email=form.get("cc_email") or None, bcc_email=form.get("bcc_email") or None,
        post_cadence_behavior=form.get("post_cadence_behavior", "complete"),
    )

    if form.get("base_mode") == "send_now":
        base_time = datetime.now()
        base_jitter = 0
    else:
        base_time, base_jitter = jitter.apply_jitter(datetime.fromisoformat(form["base_scheduled_for"]))

    base_body_html = form.get("base_body_html")
    base_send_id = sends_repo.create(
        db, thread_id=thread_id, to_email=form["to_email"],
        cc_email=form.get("cc_email") or None, bcc_email=form.get("bcc_email") or None,
        from_account=form["from_account"], subject=form["base_subject"],
        body_text=form["base_body"], body_html=clean_html(base_body_html) if base_body_html else None,
        scheduled_for=base_time.isoformat(),
        jitter_applied_minutes=base_jitter, status="scheduled",
    )

    settings = get_settings()
    for upload in form.getlist("attachments"):
        if not getattr(upload, "filename", None):
            continue
        content = upload.file.read()
        rel_path = file_storage.save(settings.attachments_dir, "send", base_send_id, upload.filename, content)
        attachments_repo.create(
            db, owner_type="send", owner_id=base_send_id, filename=upload.filename,
            content_type=upload.content_type, size_bytes=len(content), stored_path=rel_path,
        )

    if form.get("follow_up_mode") == "write_now":
        for day in cadence_days:
            subject = form.get(f"followup_subject_{day}")
            body = form.get(f"followup_body_{day}")
            if not subject or not body:
                continue
            target_time, followup_jitter = jitter.apply_jitter(base_time + timedelta(days=day))
            sends_repo.create(
                db, thread_id=thread_id, to_email=form["to_email"],
                cc_email=form.get("cc_email") or None, bcc_email=form.get("bcc_email") or None,
                from_account=form["from_account"], subject=subject, body_text=body,
                scheduled_for=target_time.isoformat(), jitter_applied_minutes=followup_jitter,
                status="scheduled",
            )

    return RedirectResponse("/threads", status_code=303)
