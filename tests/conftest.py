import sqlite3
import pytest
from app.db.connection import init_db
from fastapi.testclient import TestClient

@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    yield conn
    conn.close()

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    import importlib
    import app.main as main_module
    importlib.reload(main_module)
    return TestClient(main_module.app)

@pytest.fixture
def db_direct(client):
    from app.config import get_settings
    from app.db.connection import get_connection
    conn = get_connection(get_settings().db_path)
    yield conn
    conn.close()
