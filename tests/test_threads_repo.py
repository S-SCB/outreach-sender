import json
from app.db import threads_repo, accounts_repo
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_create_and_get(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5, 11, 18])
    row = threads_repo.get(db, tid)
    assert json.loads(row["cadence_days"]) == [5, 11, 18]
    assert row["status"] == "active"
    assert row["status_locked"] == 0

def test_set_status_system_writes_history(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    threads_repo.set_status(db, tid, "replied", changed_by="system",
                             reason="IMAP match", lock=True)
    row = threads_repo.get(db, tid)
    assert row["status"] == "replied"
    assert row["status_locked"] == 1
    history = threads_repo.status_history(db, tid)
    assert history[-1]["new_status"] == "replied"
    assert history[-1]["changed_by"] == "system"

def test_set_status_system_blocked_when_locked(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    threads_repo.set_status(db, tid, "bounced", changed_by="user",
                             reason="manual", lock=True)
    threads_repo.set_status(db, tid, "replied", changed_by="system", reason="IMAP match")
    row = threads_repo.get(db, tid)
    assert row["status"] == "bounced"  # unchanged, still locked
    assert row["status_locked"] == 1

def test_set_status_user_can_override_lock(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    threads_repo.set_status(db, tid, "bounced", changed_by="user", reason="manual", lock=True)
    threads_repo.set_status(db, tid, "active", changed_by="user", reason="undo", lock=False)
    row = threads_repo.get(db, tid)
    assert row["status"] == "active"
    assert row["status_locked"] == 0

def test_update_cadence_writes_history(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5, 11])
    threads_repo.update_cadence(db, tid, [5, 11, 18])
    row = threads_repo.get(db, tid)
    assert json.loads(row["cadence_days"]) == [5, 11, 18]

def test_list_by_status(db):
    setup_account(db)
    tid1 = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    threads_repo.create(db, to_email="z@y.com", from_account="a@gmail.com", cadence_days=[5])
    threads_repo.set_status(db, tid1, "completed", changed_by="system", reason="cadence done")
    active = [r["id"] for r in threads_repo.list_by_status(db, "active")]
    assert tid1 not in active

def test_set_status_rejects_invalid_status(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    try:
        threads_repo.set_status(db, tid, "bogus", changed_by="user", reason="x")
        assert False, "Expected ValueError"
    except ValueError as e:
        assert "Invalid status" in str(e)
