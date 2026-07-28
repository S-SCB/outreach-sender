from app.db import accounts_repo

def make_account(email="a@gmail.com", **overrides):
    fields = dict(
        email=email, app_password="x", display_name="A", domain="gmail.com",
        smtp_host="smtp.gmail.com", smtp_port=587, imap_host="imap.gmail.com",
        imap_port=993,
    )
    fields.update(overrides)
    return fields

def test_create_and_get(db):
    accounts_repo.create(db, **make_account())
    row = accounts_repo.get(db, "a@gmail.com")
    assert row["domain"] == "gmail.com"
    assert row["active"] == 1

def test_list_active_excludes_inactive(db):
    accounts_repo.create(db, **make_account("a@gmail.com"))
    accounts_repo.create(db, **make_account("b@gmail.com"))
    accounts_repo.set_active(db, "b@gmail.com", False)
    emails = {row["email"] for row in accounts_repo.list_active(db)}
    assert emails == {"a@gmail.com"}

def test_effective_daily_cap_falls_back_to_default(db):
    accounts_repo.create(db, **make_account())
    assert accounts_repo.effective_daily_cap(db, "a@gmail.com") == 20

def test_effective_daily_cap_uses_override(db):
    accounts_repo.create(db, **make_account(daily_cap_override=5))
    assert accounts_repo.effective_daily_cap(db, "a@gmail.com") == 5

def test_update_last_seen_uid(db):
    accounts_repo.create(db, **make_account())
    accounts_repo.update_last_seen_uid(db, "a@gmail.com", 42)
    assert accounts_repo.get(db, "a@gmail.com")["last_seen_uid"] == 42
