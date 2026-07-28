from datetime import datetime
from app.db import accounts_repo, sends_repo

def check(conn, account_email: str) -> dict:
    account = accounts_repo.get(conn, account_email)
    cap = accounts_repo.effective_daily_cap(conn, account_email)
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = sum(
        1 for s in sends_repo.list_sent_since(conn, today_start.isoformat())
        if s["from_account"] == account_email
    )
    over_cap = sent_today >= cap
    return {
        "sent_today": sent_today,
        "cap": cap,
        "over_cap": over_cap,
        "hard_blocked": bool(over_cap and account["hard_block_enabled"]),
    }
