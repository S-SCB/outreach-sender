from fastapi.testclient import TestClient

def test_update_settings(client):
    response = client.post("/settings", data={
        "default_daily_cap": "30", "scheduler_interval_minutes": "3",
        "imap_poll_interval_minutes": "10",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    page = client.get("/settings")
    assert "30" in page.text
