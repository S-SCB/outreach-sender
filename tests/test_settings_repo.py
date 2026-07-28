from app.db import settings_repo

def test_get_returns_seeded_default(db):
    assert settings_repo.get(db, "default_daily_cap") == "20"

def test_set_overwrites_value(db):
    settings_repo.set(db, "default_daily_cap", "35")
    assert settings_repo.get(db, "default_daily_cap") == "35"

def test_get_default_daily_cap_as_int(db):
    assert settings_repo.get_default_daily_cap(db) == 20
