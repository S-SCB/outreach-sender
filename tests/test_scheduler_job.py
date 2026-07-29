from datetime import datetime, timedelta
from unittest.mock import patch
from app.db import accounts_repo, sends_repo
from app.jobs import scheduler_job
from tests.test_accounts_repo import make_account

def test_run_once_sends_due_and_marks_sent(db, tmp_path):
    accounts_repo.create(db, **make_account())
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Hi", body_text="hi",
                             scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                             status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send") as mock_send:
        count = scheduler_job.run_once(db, str(tmp_path))
        assert count == 1
        mock_send.assert_called_once()
    row = sends_repo.get(db, sid)
    assert row["status"] == "sent"
    assert row["message_id"]

def test_run_once_marks_failed_on_smtp_error(db, tmp_path):
    accounts_repo.create(db, **make_account())
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Hi", body_text="hi",
                             scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                             status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send", side_effect=Exception("smtp down")):
        scheduler_job.run_once(db, str(tmp_path))
    assert sends_repo.get(db, sid)["status"] == "failed"

def test_run_once_ignores_not_yet_due(db, tmp_path):
    accounts_repo.create(db, **make_account())
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi",
                       scheduled_for=(datetime.now() + timedelta(hours=1)).isoformat(),
                       status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send") as mock_send:
        count = scheduler_job.run_once(db, str(tmp_path))
        assert count == 0
        mock_send.assert_not_called()

def test_run_once_continues_after_one_row_fails(db, tmp_path):
    accounts_repo.create(db, **make_account())
    sid1 = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                              subject="Hi 1", body_text="hi",
                              scheduled_for=(datetime.now() - timedelta(minutes=2)).isoformat(),
                              status="scheduled")
    sid2 = sends_repo.create(db, to_email="x2@y.com", from_account="a@gmail.com",
                              subject="Hi 2", body_text="hi",
                              scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                              status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send",
               side_effect=[Exception("smtp down"), None]):
        count = scheduler_job.run_once(db, str(tmp_path))
    assert count == 1
    row1 = sends_repo.get(db, sid1)
    row2 = sends_repo.get(db, sid2)
    assert row1["status"] == "failed"
    assert row2["status"] == "sent"
    assert row2["message_id"]

def test_run_once_skips_hard_blocked_account_leaving_row_scheduled(db, tmp_path):
    accounts_repo.create(db, **make_account(daily_cap_override=1, hard_block_enabled=True))
    sent_sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                  subject="Already sent today", status="sent")
    sends_repo.update(db, sent_sid, sent_at=datetime.now().isoformat())
    due_sid = sends_repo.create(db, to_email="z@y.com", from_account="a@gmail.com",
                                 subject="Due but capped", body_text="hi",
                                 scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                                 status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send") as mock_send:
        count = scheduler_job.run_once(db, str(tmp_path))
        mock_send.assert_not_called()
    assert count == 0
    row = sends_repo.get(db, due_sid)
    assert row["status"] == "scheduled"
    assert row["message_id"] is None

def test_run_once_hard_block_on_one_account_does_not_affect_others(db, tmp_path):
    accounts_repo.create(db, **make_account(daily_cap_override=1, hard_block_enabled=True))
    accounts_repo.create(db, **make_account(email="b@gmail.com"))
    sent_sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                  subject="Already sent today", status="sent")
    sends_repo.update(db, sent_sid, sent_at=datetime.now().isoformat())
    blocked_sid = sends_repo.create(db, to_email="z@y.com", from_account="a@gmail.com",
                                     subject="Blocked", body_text="hi",
                                     scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                                     status="scheduled")
    ok_sid = sends_repo.create(db, to_email="w@y.com", from_account="b@gmail.com",
                                subject="Not blocked", body_text="hi",
                                scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                                status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send") as mock_send:
        count = scheduler_job.run_once(db, str(tmp_path))
        mock_send.assert_called_once()
    assert count == 1
    assert sends_repo.get(db, blocked_sid)["status"] == "scheduled"
    assert sends_repo.get(db, ok_sid)["status"] == "sent"

def test_run_once_also_applies_post_cadence_behavior(db, tmp_path):
    from app.db import threads_repo
    accounts_repo.create(db, **make_account())
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="complete")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                             thread_id=tid, status="sent")
    sends_repo.update(db, sid, sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    scheduler_job.run_once(db, str(tmp_path))
    assert threads_repo.get(db, tid)["status"] == "completed"
