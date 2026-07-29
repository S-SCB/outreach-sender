from fastapi.testclient import TestClient

def test_create_account_via_form(client):
    response = client.post("/accounts", data={
        "email": "a@gmail.com", "app_password": "x", "display_name": "A",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    listing = client.get("/accounts")
    assert "a@gmail.com" in listing.text

def test_toggle_active(client):
    client.post("/accounts", data={
        "email": "a@gmail.com", "app_password": "x", "display_name": "A",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
    })
    response = client.post("/accounts/a@gmail.com/toggle-active", follow_redirects=False)
    assert response.status_code in (302, 303)

def test_create_account_accepts_cap_override_hard_block_and_warmup(client, db_direct):
    response = client.post("/accounts", data={
        "email": "b@gmail.com", "app_password": "x", "display_name": "B",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
        "daily_cap_override": "7", "hard_block_enabled": "true",
        "warmup_started_on": "2026-01-15",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = db_direct.execute(
        "SELECT * FROM accounts WHERE email = ?", ("b@gmail.com",)
    ).fetchone()
    assert row["daily_cap_override"] == 7
    assert row["hard_block_enabled"] == 1
    assert row["warmup_started_on"] == "2026-01-15"

def test_create_account_without_overrides_uses_defaults(client, db_direct):
    response = client.post("/accounts", data={
        "email": "c@gmail.com", "app_password": "x", "display_name": "C",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = db_direct.execute(
        "SELECT * FROM accounts WHERE email = ?", ("c@gmail.com",)
    ).fetchone()
    assert row["daily_cap_override"] is None
    assert row["hard_block_enabled"] == 0
    assert row["warmup_started_on"] is None

def test_update_account_persists_cap_override_hard_block_and_warmup(client, db_direct):
    client.post("/accounts", data={
        "email": "d@gmail.com", "app_password": "x", "display_name": "D",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
    })
    response = client.post("/accounts/d@gmail.com/update", data={
        "display_name": "D Updated",
        "daily_cap_override": "3",
        "hard_block_enabled": "true",
        "warmup_started_on": "2026-02-01",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = db_direct.execute(
        "SELECT * FROM accounts WHERE email = ?", ("d@gmail.com",)
    ).fetchone()
    assert row["display_name"] == "D Updated"
    assert row["daily_cap_override"] == 3
    assert row["hard_block_enabled"] == 1
    assert row["warmup_started_on"] == "2026-02-01"

def test_accounts_page_renders_edit_controls(client):
    client.post("/accounts", data={
        "email": "e@gmail.com", "app_password": "x", "display_name": "E",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
        "daily_cap_override": "4", "hard_block_enabled": "true",
        "warmup_started_on": "2026-03-01",
    })
    listing = client.get("/accounts")
    assert 'name="daily_cap_override"' in listing.text
    assert 'name="hard_block_enabled"' in listing.text
    assert 'name="warmup_started_on"' in listing.text
    assert "2026-03-01" in listing.text
