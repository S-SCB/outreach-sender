from datetime import datetime, timedelta
from app.db import sends_repo, accounts_repo
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_create_and_get(db):
    setup_account(db)
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Hi", body_text="hello", status="sent")
    row = sends_repo.get(db, sid)
    assert row["subject"] == "Hi"
    assert row["status"] == "sent"

def test_due_now_filters_by_time_and_status(db):
    setup_account(db)
    past = (datetime.now() - timedelta(minutes=1)).isoformat()
    future = (datetime.now() + timedelta(hours=1)).isoformat()
    due_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                subject="Due", scheduled_for=past, status="scheduled")
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                       subject="Future", scheduled_for=future, status="scheduled")
    due = sends_repo.due_now(db, datetime.now().isoformat())
    assert [r["id"] for r in due] == [due_id]

def test_mark_sent_updates_status_and_message_id(db):
    setup_account(db)
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.mark_sent(db, sid, "<abc@mail>", datetime.now().isoformat())
    row = sends_repo.get(db, sid)
    assert row["status"] == "sent"
    assert row["message_id"] == "<abc@mail>"

def test_mark_failed(db):
    setup_account(db)
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.mark_failed(db, sid)
    assert sends_repo.get(db, sid)["status"] == "failed"

def test_cancel_scheduled_for_thread(db):
    setup_account(db)
    from app.db import threads_repo
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Followup", thread_id=tid, status="scheduled")
    sends_repo.cancel_scheduled_for_thread(db, tid)
    assert sends_repo.get(db, sid)["status"] == "skipped"

def test_list_sent_since(db):
    setup_account(db)
    old = (datetime.now() - timedelta(days=10)).isoformat()
    recent_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                   subject="Recent", status="sent",
                                   scheduled_for=None)
    sends_repo.update(db, recent_id, sent_at=datetime.now().isoformat())
    old_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                subject="Old", status="sent")
    sends_repo.update(db, old_id, sent_at=old)
    since = (datetime.now() - timedelta(days=1)).isoformat()
    ids = [r["id"] for r in sends_repo.list_sent_since(db, since)]
    assert ids == [recent_id]
