from datetime import datetime
from pathlib import Path
from app.services import cadence, domain_stats
from app.db import sends_repo, inbox_repo

def build_markdown(conn, as_of=None) -> str:
    as_of = as_of or datetime.now()
    lines = [f"# Outreach Status Export", f"_Generated {as_of.isoformat()}_", ""]

    lines.append("## Upcoming Scheduled Sends")
    scheduled = sends_repo.list_scheduled(conn)
    if scheduled:
        for s in scheduled:
            lines.append(f"- [{s['scheduled_for']}] {s['from_account']} -> {s['to_email']}: {s['subject']}")
    else:
        lines.append("_None_")
    lines.append("")

    lines.append("## Due Follow-ups")
    due = cadence.due_this_week(conn, as_of)
    if due:
        for d in due:
            lines.append(
                f"- Thread {d['thread_id']} ({d['company'] or d['to_email']}): "
                f"day {d['cadence_day']}, due {d['due_date'].date()}, from {d['from_account']}"
            )
    else:
        lines.append("_None_")
    lines.append("")

    lines.append("## Domain Send Counts")
    stats = domain_stats.summary(conn, as_of)
    for row in stats["by_domain"]:
        lines.append(f"- {row['domain']}: today={row['today']} week={row['week']} all_time={row['all_time']}")
    lines.append("")

    lines.append("## Recent Replies/Bounces")
    recent = inbox_repo.list_all(conn)[:20]
    if recent:
        for m in recent:
            lines.append(f"- [{m['kind']}] {m['from_addr']} - {m['subject']} ({m['received_at']})")
    else:
        lines.append("_None_")
    lines.append("")

    return "\n".join(lines)

def write_export(conn, exports_dir: str, as_of=None) -> str:
    as_of = as_of or datetime.now()
    Path(exports_dir).mkdir(parents=True, exist_ok=True)
    filename = f"schedule_status_{as_of.strftime('%Y-%m-%d_%H%M%S')}.md"
    path = Path(exports_dir) / filename
    path.write_text(build_markdown(conn, as_of))
    return str(path)
