from datetime import datetime, timedelta
from app.db import accounts_repo, sends_repo
from tests.test_accounts_repo import make_account

def test_edit_scheduled_send(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", body_text="old body",
                             scheduled_for=(datetime.now() + timedelta(days=1)).isoformat(),
                             status="scheduled")
    response = client.post(f"/sends/{sid}/edit", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "subject": "New subject", "body_text": "new body",
        "scheduled_for": (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = sends_repo.get(db_direct, sid)
    assert row["subject"] == "New subject"

def test_cancel_scheduled_send(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", scheduled_for=datetime.now().isoformat(),
                             status="scheduled")
    response = client.post(f"/sends/{sid}/cancel", follow_redirects=False)
    assert response.status_code in (302, 303)
    assert sends_repo.get(db_direct, sid)["status"] == "skipped"
