"""Cross-cutting integration test proving the scheduler, IMAP polling,
matching, and cadence layers compose correctly through a shared DB
connection: a thread with a due follow-up gets its follow-up cancelled the
moment a reply to the base send is detected, and never re-suggested.
"""
from datetime import datetime, timedelta
from unittest.mock import patch

from app.db import accounts_repo, threads_repo, sends_repo
from app.jobs import scheduler_job, imap_poll_job
from tests.test_accounts_repo import make_account


def test_thread_lifecycle_reply_locks_thread_and_cancels_followup(db, tmp_path):
    accounts_repo.create(db, **make_account())

    # Thread created 10 days ago with a single follow-up step at day 5.
    created_at = datetime.now() - timedelta(days=10)
    thread_id = threads_repo.create(
        db, to_email="jane@acme.com", from_account="a@gmail.com",
        cadence_days=[5],
    )
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?",
               (created_at.isoformat(), thread_id))
    db.commit()

    # Base send: due shortly after thread creation.
    base_sid = sends_repo.create(
        db, thread_id=thread_id, to_email="jane@acme.com", from_account="a@gmail.com",
        subject="Intro", body_text="Hi Jane",
        scheduled_for=(created_at + timedelta(minutes=1)).isoformat(),
        status="scheduled",
    )
    # Day-5 follow-up: also scheduled in the past relative to wall-clock
    # "now", but not yet due relative to the scheduler tick we simulate
    # right after thread creation below.
    followup_sid = sends_repo.create(
        db, thread_id=thread_id, to_email="jane@acme.com", from_account="a@gmail.com",
        subject="Following up", body_text="Just checking in",
        scheduled_for=(created_at + timedelta(days=5)).isoformat(),
        status="scheduled",
    )

    # Step 1 (setup) is complete. Step 2: fire the scheduler shortly after
    # thread creation -- only the base send is due at this tick.
    scheduler_now = created_at + timedelta(hours=1)
    with patch("app.jobs.scheduler_job.smtp_client.send") as mock_send:
        sent_count = scheduler_job.run_once(db, str(tmp_path), now=scheduler_now)
    assert sent_count == 1
    mock_send.assert_called_once()

    base_row = sends_repo.get(db, base_sid)
    assert base_row["status"] == "sent"
    assert base_row["message_id"]

    followup_row = sends_repo.get(db, followup_sid)
    assert followup_row["status"] == "scheduled"

    # Step 3: a reply arrives referencing the base send's message id.
    def fake_fetch(conn_settings, last_uid):
        return [{
            "uid": 1, "from_addr": "jane@acme.com", "subject": "Re: Intro",
            "snippet": "Thanks for reaching out!", "body_html": None,
            "received_at": datetime.now().isoformat(),
            "in_reply_to": base_row["message_id"], "references": None,
            "attachments": [],
        }]

    total = imap_poll_job.run_once(db, str(tmp_path), fetch_fn=fake_fetch)
    assert total == 1

    # Step 4: the thread is locked into "replied" and the pending follow-up
    # is cancelled -- proving the reply is never re-suggested.
    thread_row = threads_repo.get(db, thread_id)
    assert thread_row["status"] == "replied"
    assert thread_row["status_locked"] == 1

    followup_row_after = sends_repo.get(db, followup_sid)
    assert followup_row_after["status"] == "skipped"
