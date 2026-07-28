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
