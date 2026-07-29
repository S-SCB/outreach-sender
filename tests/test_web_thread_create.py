from datetime import datetime
from app.config import get_settings
from app.db import accounts_repo, attachments_repo, sends_repo
from app.storage import files as file_storage
from tests.test_accounts_repo import make_account

def test_thread_new_form_loads(client):
    response = client.get("/threads/new")
    assert response.status_code == 200

def test_remind_later_creates_thread_and_base_send_only(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/threads/new", data={
        "company": "Acme", "contact_label": "Jane", "to_email": "jane@acme.com",
        "cc_email": "", "bcc_email": "", "from_account": "a@gmail.com",
        "cadence_days": "5,11,18", "post_cadence_behavior": "complete",
        "follow_up_mode": "remind_later",
        "base_subject": "Intro", "base_body": "Hi Jane", "base_mode": "send_now",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    thread = db_direct.execute("SELECT * FROM threads WHERE company='Acme'").fetchone()
    assert thread is not None
    sends = db_direct.execute("SELECT * FROM sends WHERE thread_id = ?", (thread["id"],)).fetchall()
    assert len(sends) == 1
    assert sends[0]["subject"] == "Intro"

def test_write_now_creates_base_and_all_followups(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/threads/new", data={
        "company": "Acme", "contact_label": "Jane", "to_email": "jane@acme.com",
        "cc_email": "", "bcc_email": "", "from_account": "a@gmail.com",
        "cadence_days": "5,11", "post_cadence_behavior": "complete",
        "follow_up_mode": "write_now",
        "base_subject": "Intro", "base_body": "Hi Jane", "base_mode": "send_now",
        "followup_subject_5": "Following up", "followup_body_5": "Just checking in",
        "followup_subject_11": "One more try", "followup_body_11": "Last note",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    thread = db_direct.execute("SELECT * FROM threads WHERE company='Acme'").fetchone()
    sends = db_direct.execute(
        "SELECT * FROM sends WHERE thread_id = ? ORDER BY id", (thread["id"],)
    ).fetchall()
    assert len(sends) == 3
    assert sends[1]["subject"] == "Following up"
    assert sends[1]["status"] == "scheduled"
    assert sends[2]["subject"] == "One more try"

def test_thread_creation_sanitizes_html_and_stores_attachment(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    attachment_bytes = b"%PDF-1.4 fake"
    response = client.post(
        "/threads/new",
        data={
            "company": "Acme", "contact_label": "Jane", "to_email": "jane@acme.com",
            "cc_email": "", "bcc_email": "", "from_account": "a@gmail.com",
            "cadence_days": "5,11,18", "post_cadence_behavior": "complete",
            "follow_up_mode": "remind_later",
            "base_subject": "Intro", "base_body": "Hi Jane",
            "base_body_html": "<p>Hello <script>alert(1)</script><b>world</b></p>",
            "base_mode": "send_now",
        },
        files={"attachments": ("resume.pdf", attachment_bytes, "application/pdf")},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    thread = db_direct.execute("SELECT * FROM threads WHERE company='Acme'").fetchone()
    assert thread is not None
    row = db_direct.execute(
        "SELECT * FROM sends WHERE thread_id = ? AND subject='Intro'", (thread["id"],)
    ).fetchone()
    assert row is not None
    assert "<script>" not in row["body_html"]
    assert "<b>world</b>" in row["body_html"]

    atts = attachments_repo.list_for(db_direct, "send", row["id"])
    assert len(atts) == 1
    assert atts[0]["filename"] == "resume.pdf"
    assert atts[0]["content_type"] == "application/pdf"
    assert atts[0]["size_bytes"] == len(attachment_bytes)

    settings = get_settings()
    on_disk = file_storage.read(settings.attachments_dir, atts[0]["stored_path"])
    assert on_disk == attachment_bytes

def test_write_now_with_nonstandard_cadence_missing_fields_errors_and_creates_nothing(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/threads/new", data={
        "company": "Acme", "contact_label": "Jane", "to_email": "jane@acme.com",
        "cc_email": "", "bcc_email": "", "from_account": "a@gmail.com",
        "cadence_days": "3,7,14", "post_cadence_behavior": "complete",
        "follow_up_mode": "write_now",
        "base_subject": "Intro", "base_body": "Hi Jane", "base_mode": "send_now",
        # Only the default day-5/11/18 fields are filled in, none of which
        # match the 3/7/14 cadence the user actually typed.
        "followup_subject_5": "Following up", "followup_body_5": "Just checking in",
    })
    assert response.status_code == 200
    assert "day 3 is missing" in response.text.lower()
    assert db_direct.execute(
        "SELECT * FROM threads WHERE company='Acme'"
    ).fetchone() is None
    assert db_direct.execute(
        "SELECT * FROM sends WHERE subject = 'Intro'"
    ).fetchone() is None

def test_thread_creation_blocked_when_hard_capped(client, db_direct):
    accounts_repo.create(db_direct, **make_account(daily_cap_override=1, hard_block_enabled=True))
    sid = sends_repo.create(db_direct, to_email="z@z.com", from_account="a@gmail.com", subject="X")
    sends_repo.update(db_direct, sid, status="sent", sent_at=datetime.now().isoformat())
    response = client.post("/threads/new", data={
        "company": "Blocked Co", "contact_label": "Jane", "to_email": "jane@acme.com",
        "cc_email": "", "bcc_email": "", "from_account": "a@gmail.com",
        "cadence_days": "5,11,18", "post_cadence_behavior": "complete",
        "follow_up_mode": "remind_later",
        "base_subject": "Intro", "base_body": "Hi Jane", "base_mode": "send_now",
    })
    assert response.status_code == 200
    assert "cap" in response.text.lower()
    assert db_direct.execute(
        "SELECT * FROM threads WHERE company='Blocked Co'"
    ).fetchone() is None
    assert db_direct.execute(
        "SELECT * FROM sends WHERE subject = 'Intro'"
    ).fetchone() is None
