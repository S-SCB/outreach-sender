import importlib
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

def test_app_boots_and_dashboard_route_exists(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    from app.main import app
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200


def test_lifespan_starts_scheduler_with_both_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    import app.main as main_module
    importlib.reload(main_module)
    with TestClient(main_module.app) as client:
        response = client.get("/")
        assert response.status_code == 200
    # by exiting the `with` block, shutdown already ran without raising


def test_lifespan_registers_scheduler_and_imap_jobs_with_configured_intervals(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    import app.main as main_module
    importlib.reload(main_module)

    mock_add_job = MagicMock()
    monkeypatch.setattr(main_module.AsyncIOScheduler, "add_job", mock_add_job)

    with TestClient(main_module.app):
        pass
    # by exiting the `with` block, scheduler.shutdown() already ran without raising

    assert mock_add_job.call_count == 2

    registered_funcs = [call.args[0] for call in mock_add_job.call_args_list]
    registered_minutes = [call.kwargs["minutes"] for call in mock_add_job.call_args_list]

    assert registered_funcs == [main_module._run_scheduler_tick, main_module._run_imap_poll]
    # seeded defaults from app/db/schema.sql: scheduler_interval_minutes=2, imap_poll_interval_minutes=5
    assert registered_minutes == [2, 5]
