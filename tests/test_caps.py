from datetime import datetime
from app.db import accounts_repo, sends_repo
from app.services import caps
from tests.test_accounts_repo import make_account

def test_check_under_cap(db):
    accounts_repo.create(db, **make_account())
    result = caps.check(db, "a@gmail.com")
    assert result == {"sent_today": 0, "cap": 20, "over_cap": False, "hard_blocked": False}

def test_check_over_cap_warns_without_hard_block(db):
    accounts_repo.create(db, **make_account(daily_cap_override=1))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.update(db, sid, status="sent", sent_at=datetime.now().isoformat())
    sid2 = sends_repo.create(db, to_email="y@y.com", from_account="a@gmail.com", subject="Hi2")
    sends_repo.update(db, sid2, status="sent", sent_at=datetime.now().isoformat())
    result = caps.check(db, "a@gmail.com")
    assert result["over_cap"] is True
    assert result["hard_blocked"] is False

def test_check_hard_blocked_when_enabled(db):
    accounts_repo.create(db, **make_account(daily_cap_override=1, hard_block_enabled=True))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.update(db, sid, status="sent", sent_at=datetime.now().isoformat())
    sid2 = sends_repo.create(db, to_email="y@y.com", from_account="a@gmail.com", subject="Hi2")
    sends_repo.update(db, sid2, status="sent", sent_at=datetime.now().isoformat())
    assert caps.check(db, "a@gmail.com")["hard_blocked"] is True
