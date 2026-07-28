from datetime import datetime, timedelta
from app.db import accounts_repo, threads_repo, sends_repo
from tests.test_accounts_repo import make_account

def test_dashboard_shows_due_today_and_domain_stats(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    created = datetime.now() - timedelta(days=5)
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db_direct.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sid = sends_repo.create(db_direct, to_email="z@z.com", from_account="a@gmail.com", subject="Sent")
    sends_repo.update(db_direct, sid, status="sent", sent_at=datetime.now().isoformat())
    db_direct.commit()

    response = client.get("/")
    assert response.status_code == 200
    assert "Due Today" in response.text
    assert "gmail.com" in response.text
