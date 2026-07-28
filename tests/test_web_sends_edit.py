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

def test_edit_form_404_for_already_sent_send(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", scheduled_for=datetime.now().isoformat(),
                             status="sent")
    response = client.get(f"/sends/{sid}/edit", follow_redirects=False)
    assert response.status_code == 404

def test_submit_edit_404_for_already_sent_send(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", scheduled_for=datetime.now().isoformat(),
                             status="sent")
    response = client.post(f"/sends/{sid}/edit", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "subject": "New subject", "body_text": "new body",
        "scheduled_for": (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
    }, follow_redirects=False)
    assert response.status_code == 404
    # Verify the send was not modified
    row = sends_repo.get(db_direct, sid)
    assert row["subject"] == "Old"

def test_cancel_404_for_already_sent_send(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", scheduled_for=datetime.now().isoformat(),
                             status="sent")
    response = client.post(f"/sends/{sid}/cancel", follow_redirects=False)
    assert response.status_code == 404
    # Verify the send was not modified
    row = sends_repo.get(db_direct, sid)
    assert row["status"] == "sent"

def test_edit_nonexistent_send_returns_404(client):
    response = client.get("/sends/99999/edit", follow_redirects=False)
    assert response.status_code == 404

def test_edit_with_time_change_applies_jitter(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    original_time = datetime.now() + timedelta(days=1)
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", body_text="old body",
                             scheduled_for=original_time.isoformat(),
                             status="scheduled", jitter_applied_minutes=0)

    new_time = datetime.now() + timedelta(days=2)
    response = client.post(f"/sends/{sid}/edit", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "subject": "Old", "body_text": "old body",
        "scheduled_for": new_time.strftime("%Y-%m-%dT%H:%M"),
    }, follow_redirects=False)
    assert response.status_code in (302, 303)

    row = sends_repo.get(db_direct, sid)
    # Jitter should have been applied
    assert row["jitter_applied_minutes"] != 0
    # Stored time should not be the raw submitted time (jitter was applied)
    assert row["scheduled_for"] != new_time.replace(second=0, microsecond=0).isoformat()

def test_edit_without_time_change_preserves_jitter(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    original_time = (datetime.now() + timedelta(days=1)).replace(second=0, microsecond=0)
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", body_text="old body",
                             scheduled_for=original_time.isoformat(),
                             status="scheduled", jitter_applied_minutes=5)

    # Submit same time but different subject
    response = client.post(f"/sends/{sid}/edit", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "subject": "New subject", "body_text": "old body",
        "scheduled_for": original_time.strftime("%Y-%m-%dT%H:%M"),
    }, follow_redirects=False)
    assert response.status_code in (302, 303)

    row = sends_repo.get(db_direct, sid)
    # Jitter should be preserved (not re-randomized)
    assert row["jitter_applied_minutes"] == 5
    # Time should be unchanged
    assert row["scheduled_for"] == original_time.isoformat()
