from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import accounts_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/accounts")
def list_accounts(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse(request, "accounts.html", {
        "request": request, "accounts": accounts_repo.list_all(db),
    })

@router.post("/accounts")
def create_account(
    email: str = Form(...), app_password: str = Form(...),
    display_name: str = Form(""), domain: str = Form(...),
    smtp_host: str = Form(...), smtp_port: int = Form(...),
    imap_host: str = Form(...), imap_port: int = Form(...),
    daily_cap_override: str = Form(""), hard_block_enabled: bool = Form(False),
    warmup_started_on: str = Form(""),
    db=Depends(get_db),
):
    accounts_repo.create(
        db, email=email, app_password=app_password, display_name=display_name,
        domain=domain, smtp_host=smtp_host, smtp_port=smtp_port,
        imap_host=imap_host, imap_port=imap_port,
        daily_cap_override=int(daily_cap_override) if daily_cap_override else None,
        hard_block_enabled=hard_block_enabled,
        warmup_started_on=warmup_started_on or None,
    )
    return RedirectResponse("/accounts", status_code=303)

@router.post("/accounts/{email}/toggle-active")
def toggle_active(email: str, db=Depends(get_db)):
    row = accounts_repo.get(db, email)
    accounts_repo.set_active(db, email, not bool(row["active"]))
    return RedirectResponse("/accounts", status_code=303)

@router.post("/accounts/{email}/update")
def update_account(
    email: str, display_name: str = Form(""),
    daily_cap_override: str = Form(""), hard_block_enabled: bool = Form(False),
    warmup_started_on: str = Form(""),
    db=Depends(get_db),
):
    accounts_repo.update(
        db, email,
        display_name=display_name,
        daily_cap_override=int(daily_cap_override) if daily_cap_override else None,
        hard_block_enabled=int(hard_block_enabled),
        warmup_started_on=warmup_started_on or None,
    )
    return RedirectResponse("/accounts", status_code=303)
