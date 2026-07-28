from datetime import datetime, timedelta
from app.db import accounts_repo, sends_repo
from app.services import domain_stats
from tests.test_accounts_repo import make_account

def test_summary_totals_by_account_and_domain(db):
    accounts_repo.create(db, **make_account("a@gmail.com", domain="gmail.com"))
    accounts_repo.create(db, **make_account("b@baij.co.in", domain="baij.co.in"))
    for email in ("a@gmail.com", "a@gmail.com", "b@baij.co.in"):
        sid = sends_repo.create(db, to_email="x@y.com", from_account=email, subject="Hi")
        sends_repo.update(db, sid, status="sent", sent_at=datetime.now().isoformat())
    result = domain_stats.summary(db)
    by_email = {r["email"]: r["today"] for r in result["by_account"]}
    assert by_email["a@gmail.com"] == 2
    assert by_email["b@baij.co.in"] == 1
    by_domain = {r["domain"]: r["today"] for r in result["by_domain"]}
    assert by_domain["gmail.com"] == 2
