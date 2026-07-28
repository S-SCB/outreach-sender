from app.config import get_settings
from app.db import accounts_repo, attachments_repo
from app.storage import files as file_storage
from tests.test_accounts_repo import make_account

def test_compose_sanitizes_html_and_stores_attachment(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    attachment_bytes = b"%PDF-1.4 fake"
    response = client.post(
        "/compose",
        data={
            "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
            "from_account": "a@gmail.com", "subject": "Hi",
            "body_text": "Hello", "body_html": "<p>Hello <script>alert(1)</script><b>world</b></p>",
            "mode": "send_now",
        },
        files={"attachments": ("resume.pdf", attachment_bytes, "application/pdf")},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    row = db_direct.execute("SELECT * FROM sends WHERE subject='Hi'").fetchone()
    assert "<script>" not in row["body_html"]
    assert "<b>world</b>" in row["body_html"]
    atts = attachments_repo.list_for(db_direct, "send", row["id"])
    assert len(atts) == 1
    assert atts[0]["filename"] == "resume.pdf"
    assert atts[0]["content_type"] == "application/pdf"
    assert atts[0]["size_bytes"] == len(attachment_bytes)

    # Confirm the bytes were actually written to disk at the recorded path,
    # not just that a DB row was created.
    settings = get_settings()
    on_disk = file_storage.read(settings.attachments_dir, atts[0]["stored_path"])
    assert on_disk == attachment_bytes
