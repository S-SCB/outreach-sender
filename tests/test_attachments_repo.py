from datetime import datetime
from app.db import attachments_repo, accounts_repo, sends_repo
from tests.test_accounts_repo import make_account

def test_create_and_list_for(db):
    accounts_repo.create(db, **make_account())
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    attachments_repo.create(db, owner_type="send", owner_id=sid, filename="resume.pdf",
                             content_type="application/pdf", size_bytes=1234,
                             stored_path=f"send_{sid}/resume.pdf")
    rows = attachments_repo.list_for(db, "send", sid)
    assert len(rows) == 1
    assert rows[0]["filename"] == "resume.pdf"
