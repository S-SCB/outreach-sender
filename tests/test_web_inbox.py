from datetime import datetime
from app.db import accounts_repo, inbox_repo, attachments_repo
from app.storage import files
from app.config import get_settings
from tests.test_accounts_repo import make_account

def test_inbox_lists_messages(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    inbox_repo.create(db_direct, account_email="a@gmail.com", kind="reply",
                       from_addr="x@y.com", subject="Re: Hi", snippet="thanks",
                       received_at=datetime.now().isoformat())
    response = client.get("/inbox")
    assert response.status_code == 200
    assert "Re: Hi" in response.text

def test_inbox_shows_attachment_download_link(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    msg_id = inbox_repo.create(db_direct, account_email="a@gmail.com", kind="reply",
                                from_addr="x@y.com", subject="My resume", snippet="see attached",
                                received_at=datetime.now().isoformat())
    settings = get_settings()
    rel_path = files.save(settings.attachments_dir, "inbox_message", msg_id, "resume.pdf", b"%PDF-1.4 fake")
    att_id = attachments_repo.create(db_direct, owner_type="inbox_message", owner_id=msg_id,
                                      filename="resume.pdf", content_type="application/pdf",
                                      size_bytes=13, stored_path=rel_path)
    response = client.get("/inbox")
    assert f"/attachments/{att_id}/download" in response.text

def test_download_attachment_returns_file_bytes(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    msg_id = inbox_repo.create(db_direct, account_email="a@gmail.com", kind="reply",
                                from_addr="x@y.com", subject="My resume", snippet="see attached",
                                received_at=datetime.now().isoformat())
    settings = get_settings()
    rel_path = files.save(settings.attachments_dir, "inbox_message", msg_id, "resume.pdf", b"%PDF-1.4 fake")
    att_id = attachments_repo.create(db_direct, owner_type="inbox_message", owner_id=msg_id,
                                      filename="resume.pdf", content_type="application/pdf",
                                      size_bytes=13, stored_path=rel_path)
    response = client.get(f"/attachments/{att_id}/download")
    assert response.status_code == 200
    assert response.content == b"%PDF-1.4 fake"

def test_download_attachment_404_when_missing(client):
    response = client.get("/attachments/9999/download")
    assert response.status_code == 404
