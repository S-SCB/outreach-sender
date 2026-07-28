import json
from datetime import datetime
from app.db import accounts_repo, threads_repo, sends_repo, inbox_repo
from tests.test_accounts_repo import make_account

def test_threads_list(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                         cadence_days=[5], company="Acme")
    response = client.get("/threads")
    assert response.status_code == 200
    assert "Acme" in response.text

def test_thread_detail_shows_conversation(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], company="Acme")
    sid = sends_repo.create(db_direct, thread_id=tid, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Intro")
    sends_repo.update(db_direct, sid, status="sent", sent_at=datetime.now().isoformat())
    inbox_repo.create(db_direct, account_email="a@gmail.com", thread_id=tid, kind="reply",
                       from_addr="x@y.com", subject="Re: Intro", snippet="thanks",
                       received_at=datetime.now().isoformat())
    response = client.get(f"/threads/{tid}")
    assert "Intro" in response.text
    assert "thanks" in response.text

def test_manual_status_override(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    response = client.post(f"/threads/{tid}/status", data={
        "status": "paused", "reason": "waiting on client",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    assert threads_repo.get(db_direct, tid)["status"] == "paused"

def test_manual_status_override_locks_thread_on_terminal_status(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    response = client.post(f"/threads/{tid}/status", data={
        "status": "replied", "reason": "client replied",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = threads_repo.get(db_direct, tid)
    assert row["status"] == "replied"
    assert row["status_locked"] == 1

def test_manual_status_override_does_not_lock_on_active_or_paused(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    response = client.post(f"/threads/{tid}/status", data={
        "status": "active", "reason": "resuming",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = threads_repo.get(db_direct, tid)
    assert row["status"] == "active"
    assert row["status_locked"] == 0

def test_cadence_edit(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    response = client.post(f"/threads/{tid}/cadence", data={
        "cadence_days": "5,11,18",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    assert json.loads(threads_repo.get(db_direct, tid)["cadence_days"]) == [5, 11, 18]

def test_thread_detail_404_for_nonexistent_thread(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.get("/threads/999")
    assert response.status_code == 404

def test_update_status_404_for_nonexistent_thread(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/threads/999/status", data={
        "status": "paused", "reason": "x",
    }, follow_redirects=False)
    assert response.status_code == 404

def test_update_cadence_404_for_nonexistent_thread(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/threads/999/cadence", data={
        "cadence_days": "5,11",
    }, follow_redirects=False)
    assert response.status_code == 404

def test_update_status_rejects_invalid_status(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    response = client.post(f"/threads/{tid}/status", data={
        "status": "bogus", "reason": "x",
    }, follow_redirects=False)
    assert response.status_code == 200
    assert "Invalid status" in response.text
    assert threads_repo.get(db_direct, tid)["status"] == "active"

def test_cadence_form_prefill_is_comma_separated_and_round_trips(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5, 11, 18])
    detail_response = client.get(f"/threads/{tid}")
    assert 'value="5,11,18"' in detail_response.text

    # Resubmitting the exact pre-filled value (as a real user would, unchanged) must not error.
    resubmit_response = client.post(f"/threads/{tid}/cadence", data={
        "cadence_days": "5,11,18",
    }, follow_redirects=False)
    assert resubmit_response.status_code in (302, 303)
    assert json.loads(threads_repo.get(db_direct, tid)["cadence_days"]) == [5, 11, 18]
