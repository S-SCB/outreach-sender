from app.db import accounts_repo, attachments_repo
from app.jobs import imap_poll_job
from tests.test_accounts_repo import make_account

def test_run_once_processes_messages_and_advances_uid(db, tmp_path):
    accounts_repo.create(db, **make_account())

    def fake_fetch(conn_settings, last_uid):
        return [
            {"uid": 5, "from_addr": "x@y.com", "subject": "Re: Hi", "snippet": "thanks",
             "body_html": None, "received_at": "2026-01-01T09:00:00",
             "in_reply_to": None, "references": None, "attachments": []},
        ]

    count = imap_poll_job.run_once(db, str(tmp_path), fetch_fn=fake_fetch)
    assert count == 1
    assert accounts_repo.get(db, "a@gmail.com")["last_seen_uid"] == 5

def test_run_once_stores_message_attachments(db, tmp_path):
    accounts_repo.create(db, **make_account())

    def fake_fetch(conn_settings, last_uid):
        return [
            {"uid": 9, "from_addr": "x@y.com", "subject": "My resume", "snippet": "see attached",
             "body_html": None, "received_at": "2026-01-01T09:00:00",
             "in_reply_to": None, "references": None,
             "attachments": [("resume.pdf", b"%PDF-1.4 fake", "application/pdf")]},
        ]

    imap_poll_job.run_once(db, str(tmp_path), fetch_fn=fake_fetch)
    inbox_row = db.execute("SELECT id FROM inbox_messages WHERE subject='My resume'").fetchone()
    stored = attachments_repo.list_for(db, "inbox_message", inbox_row["id"])
    assert len(stored) == 1
    assert stored[0]["filename"] == "resume.pdf"

def test_run_once_skips_inactive_accounts(db, tmp_path):
    accounts_repo.create(db, **make_account())
    accounts_repo.set_active(db, "a@gmail.com", False)

    def fake_fetch(conn_settings, last_uid):
        raise AssertionError("should not be called for inactive accounts")

    count = imap_poll_job.run_once(db, str(tmp_path), fetch_fn=fake_fetch)
    assert count == 0
