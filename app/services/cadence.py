import json
from datetime import datetime, timedelta
from app.db import threads_repo, sends_repo

def _day_offset(ref: datetime, created_at: datetime) -> int:
    """Day offset of `ref` relative to `created_at`, rounded to the nearest
    whole day rather than floored. Send timestamps land within +/-30 minutes
    of the exact day boundary due to jitter (see jitter.apply_jitter), so a
    naive `.days` truncation would map a negatively-jittered timestamp (e.g.
    day 5 minus 20 minutes) down to day 4 instead of day 5."""
    return round((ref - created_at).total_seconds() / 86400)

def _covered_days(conn, thread_id: int) -> set[int]:
    thread = threads_repo.get(conn, thread_id)
    created_at = datetime.fromisoformat(thread["created_at"])
    covered = set()
    for send in sends_repo.list_by_thread(conn, thread_id):
        if send["status"] in ("scheduled", "sent"):
            ref = send["sent_at"] or send["scheduled_for"]
            if ref:
                covered.add(_day_offset(datetime.fromisoformat(ref), created_at))
    return covered

def due_steps(conn, as_of: datetime) -> list[dict]:
    results = []
    for thread in threads_repo.list_by_status(conn, "active"):
        created_at = datetime.fromisoformat(thread["created_at"])
        covered = _covered_days(conn, thread["id"])
        for day in json.loads(thread["cadence_days"]):
            due_date = created_at + timedelta(days=day)
            if due_date > as_of:
                continue
            if day in covered:
                continue
            last_send = sends_repo.last_sent_for_thread(conn, thread["id"])
            last_sent_at = datetime.fromisoformat(last_send["sent_at"]) if last_send else created_at
            results.append({
                "thread_id": thread["id"],
                "company": thread["company"],
                "contact_label": thread["contact_label"],
                "to_email": thread["to_email"],
                "from_account": thread["from_account"],
                "cadence_day": day,
                "days_since_last_send": (as_of - last_sent_at).days,
                "due_date": due_date,
            })
    return results

def due_today(conn, as_of: datetime | None = None) -> list[dict]:
    as_of = as_of or datetime.now()
    # due_steps already only returns steps with due_date <= as_of, which
    # implies due_date.date() <= as_of.date() -- i.e. an overdue-but-still-
    # uncovered step keeps showing up in "due today" rather than silently
    # dropping off once its calendar day passes.
    return due_steps(conn, as_of)

def due_this_week(conn, as_of: datetime | None = None) -> list[dict]:
    as_of = as_of or datetime.now()
    week_end = as_of + timedelta(days=7)
    return due_steps(conn, week_end)

def _cadence_fully_sent(conn, thread) -> bool:
    created_at = datetime.fromisoformat(thread["created_at"])
    sent_days = set()
    for send in sends_repo.list_by_thread(conn, thread["id"]):
        if send["status"] == "sent" and send["sent_at"]:
            sent_days.add(_day_offset(datetime.fromisoformat(send["sent_at"]), created_at))
    return all(day in sent_days for day in json.loads(thread["cadence_days"]))

def apply_post_cadence_behavior(conn, as_of: datetime | None = None) -> int:
    as_of = as_of or datetime.now()
    completed = 0
    for thread in threads_repo.list_by_status(conn, "active"):
        if thread["post_cadence_behavior"] != "complete":
            continue
        if _cadence_fully_sent(conn, thread):
            threads_repo.set_status(conn, thread["id"], "completed",
                                     changed_by="system", reason="cadence finished")
            completed += 1
    return completed

def needs_manual_followup(conn) -> list[dict]:
    results = []
    for thread in threads_repo.list_by_status(conn, "active"):
        if thread["post_cadence_behavior"] != "manual_task":
            continue
        if _cadence_fully_sent(conn, thread):
            results.append({
                "thread_id": thread["id"], "company": thread["company"],
                "contact_label": thread["contact_label"], "to_email": thread["to_email"],
                "from_account": thread["from_account"],
            })
    return results
