from app.db import accounts_repo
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
