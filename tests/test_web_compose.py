from app.db import accounts_repo
from tests.test_accounts_repo import make_account

def test_compose_form_loads(client, db_direct):
    response = client.get("/compose")
    assert response.status_code == 200
    assert "Compose" in response.text

def test_send_now_creates_send_row(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/compose", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "from_account": "a@gmail.com", "subject": "Hi", "body_text": "Hello",
        "mode": "send_now",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = db_direct.execute("SELECT * FROM sends WHERE subject = 'Hi'").fetchone()
    assert row["status"] == "scheduled"  # picked up by the very next scheduler tick

def test_schedule_applies_jitter(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/compose", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "from_account": "a@gmail.com", "subject": "Later", "body_text": "Hello",
        "mode": "schedule", "scheduled_for": "2026-08-01T09:00",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = db_direct.execute("SELECT * FROM sends WHERE subject = 'Later'").fetchone()
    assert row["scheduled_for"] != "2026-08-01T09:00:00"
    assert row["jitter_applied_minutes"] != 0

def test_hard_blocked_account_rejected(client, db_direct):
    from datetime import datetime
    from app.db import sends_repo
    accounts_repo.create(db_direct, **make_account(daily_cap_override=1, hard_block_enabled=True))
    sid = sends_repo.create(db_direct, to_email="z@z.com", from_account="a@gmail.com", subject="X")
    sends_repo.update(db_direct, sid, status="sent", sent_at=datetime.now().isoformat())
    response = client.post("/compose", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "from_account": "a@gmail.com", "subject": "Blocked", "body_text": "Hello",
        "mode": "send_now",
    })
    assert response.status_code == 200
    assert "cap" in response.text.lower()
    assert db_direct.execute("SELECT * FROM sends WHERE subject = 'Blocked'").fetchone() is None

def test_schedule_with_empty_datetime_shows_error_not_500(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/compose", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "from_account": "a@gmail.com", "subject": "NoDatetime", "body_text": "Hello",
        "mode": "schedule", "scheduled_for": "",
    })
    assert response.status_code == 200
    assert "valid date" in response.text.lower()
    assert db_direct.execute(
        "SELECT * FROM sends WHERE subject = 'NoDatetime'"
    ).fetchone() is None
