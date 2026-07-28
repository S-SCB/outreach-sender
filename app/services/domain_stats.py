from datetime import datetime, timedelta
from app.db import accounts_repo, sends_repo

def summary(conn, as_of=None) -> dict:
    as_of = as_of or datetime.now()
    today_start = as_of.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=7)
    accounts = accounts_repo.list_all(conn)
    all_sent = sends_repo.list_sent_since(conn, "1970-01-01")

    def count_for(email, since):
        return sum(1 for s in all_sent if s["from_account"] == email and s["sent_at"] >= since)

    by_account = []
    for acc in accounts:
        by_account.append({
            "email": acc["email"],
            "domain": acc["domain"],
            "today": count_for(acc["email"], today_start.isoformat()),
            "week": count_for(acc["email"], week_start.isoformat()),
            "all_time": count_for(acc["email"], "1970-01-01"),
        })

    domains = {acc["domain"] for acc in accounts}
    by_domain = []
    for domain in domains:
        emails = [a["email"] for a in accounts if a["domain"] == domain]
        by_domain.append({
            "domain": domain,
            "today": sum(count_for(e, today_start.isoformat()) for e in emails),
            "week": sum(count_for(e, week_start.isoformat()) for e in emails),
            "all_time": sum(count_for(e, "1970-01-01") for e in emails),
        })
    return {"by_account": by_account, "by_domain": by_domain}
