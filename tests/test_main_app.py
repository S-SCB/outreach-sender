from fastapi.testclient import TestClient

def test_app_boots_and_dashboard_route_exists(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    from app.main import app
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200
