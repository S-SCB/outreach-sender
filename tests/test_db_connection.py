def test_init_db_creates_all_tables(db):
    tables = {row["name"] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}
    expected = {
        "settings", "accounts", "threads", "thread_status_history",
        "thread_cadence_history", "sends", "inbox_messages", "attachments",
    }
    assert expected.issubset(tables)

def test_init_db_seeds_default_settings(db):
    row = db.execute(
        "SELECT value FROM settings WHERE key = 'default_daily_cap'"
    ).fetchone()
    assert row["value"] == "20"
