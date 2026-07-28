from datetime import datetime
from app.db import inbox_repo, accounts_repo
from tests.test_accounts_repo import make_account

def test_create_and_list_all(db):
    accounts_repo.create(db, **make_account())
    inbox_repo.create(db, account_email="a@gmail.com", kind="reply", from_addr="x@y.com",
                       subject="Re: Hi", snippet="thanks", received_at=datetime.now().isoformat())
    rows = inbox_repo.list_all(db)
    assert len(rows) == 1
    assert rows[0]["kind"] == "reply"

def test_list_by_thread(db):
    accounts_repo.create(db, **make_account())
    from app.db import threads_repo
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    inbox_repo.create(db, account_email="a@gmail.com", kind="reply", from_addr="x@y.com",
                       subject="Re: Hi", snippet="thanks", received_at=datetime.now().isoformat(),
                       thread_id=tid)
    assert len(inbox_repo.list_by_thread(db, tid)) == 1
