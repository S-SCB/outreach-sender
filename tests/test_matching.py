from datetime import datetime
from app.db import accounts_repo, threads_repo, sends_repo, attachments_repo
from app.services import matching
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_classify_kind_bounce_by_sender():
    assert matching.classify_kind("mailer-daemon@gmail.com", "Failure") == "bounce"

def test_classify_kind_bounce_by_subject():
    assert matching.classify_kind("someone@x.com", "Undelivered Mail Returned to Sender") == "bounce"

def test_classify_kind_reply_otherwise():
    assert matching.classify_kind("someone@x.com", "Re: Hello") == "reply"

def test_find_matching_send_via_in_reply_to(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi",
                             thread_id=tid, status="sent", message_id="<abc@mail>")
    row = matching.find_matching_send(db, in_reply_to="<abc@mail>", references=None)
    assert row["id"] == sid

def test_process_incoming_reply_locks_thread_and_cancels_followups(db, tmp_path):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi",
                       thread_id=tid, status="sent", message_id="<abc@mail>")
    followup_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                     subject="F/U", thread_id=tid, status="scheduled",
                                     scheduled_for=datetime.now().isoformat())
    result = matching.process_incoming(
        db, account_email="a@gmail.com", from_addr="x@y.com", subject="Re: Hi",
        snippet="thanks", body_html="<p>thanks</p>", received_at=datetime.now().isoformat(),
        in_reply_to="<abc@mail>", references=None, attachments_base_dir=str(tmp_path),
    )
    assert result["thread_id"] == tid
    thread = threads_repo.get(db, tid)
    assert thread["status"] == "replied"
    assert thread["status_locked"] == 1
    assert sends_repo.get(db, followup_id)["status"] == "skipped"

def test_process_incoming_unmatched_is_recorded_as_other(db, tmp_path):
    setup_account(db)
    result = matching.process_incoming(
        db, account_email="a@gmail.com", from_addr="random@x.com", subject="Hello",
        snippet="hi", body_html=None, received_at=datetime.now().isoformat(),
        in_reply_to=None, references=None, attachments_base_dir=str(tmp_path),
    )
    assert result["thread_id"] is None
    assert result["kind"] == "other"

def test_process_incoming_stores_attachments(db, tmp_path):
    setup_account(db)
    result = matching.process_incoming(
        db, account_email="a@gmail.com", from_addr="x@y.com", subject="My resume",
        snippet="see attached", body_html=None, received_at=datetime.now().isoformat(),
        in_reply_to=None, references=None, attachments_base_dir=str(tmp_path),
        attachments=[("resume.pdf", b"%PDF-1.4 fake", "application/pdf")],
    )
    stored = attachments_repo.list_for(db, "inbox_message", result["id"])
    assert len(stored) == 1
    assert stored[0]["filename"] == "resume.pdf"
    assert (tmp_path / stored[0]["stored_path"]).read_bytes() == b"%PDF-1.4 fake"
