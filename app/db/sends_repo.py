import sqlite3
from datetime import datetime

def create(conn: sqlite3.Connection, *, to_email, from_account, subject,
           body_html=None, body_text=None, thread_id=None, cc_email=None,
           bcc_email=None, scheduled_for=None, jitter_applied_minutes=0,
           status="scheduled", message_id=None, in_reply_to=None) -> int:
    cur = conn.execute(
        """INSERT INTO sends
           (thread_id, to_email, cc_email, bcc_email, from_account, subject,
            body_html, body_text, scheduled_for, jitter_applied_minutes,
            message_id, status, in_reply_to)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (thread_id, to_email, cc_email, bcc_email, from_account, subject,
         body_html, body_text, scheduled_for, jitter_applied_minutes,
         message_id, status, in_reply_to),
    )
    conn.commit()
    return cur.lastrowid

def get(conn: sqlite3.Connection, send_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM sends WHERE id = ?", (send_id,)).fetchone()

def update(conn: sqlite3.Connection, send_id: int, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE sends SET {cols} WHERE id = ?", (*fields.values(), send_id))
    conn.commit()

def due_now(conn: sqlite3.Connection, now_iso: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM sends WHERE status = 'scheduled' AND scheduled_for <= ?",
        (now_iso,),
    ).fetchall()

def mark_sent(conn: sqlite3.Connection, send_id: int, message_id: str, sent_at_iso: str) -> None:
    update(conn, send_id, status="sent", message_id=message_id, sent_at=sent_at_iso)

def mark_failed(conn: sqlite3.Connection, send_id: int) -> None:
    update(conn, send_id, status="failed")

def cancel_scheduled_for_thread(conn: sqlite3.Connection, thread_id: int) -> None:
    conn.execute(
        "UPDATE sends SET status = 'skipped' WHERE thread_id = ? AND status = 'scheduled'",
        (thread_id,),
    )
    conn.commit()

def list_scheduled(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM sends WHERE status = 'scheduled' ORDER BY scheduled_for"
    ).fetchall()

def list_by_thread(conn: sqlite3.Connection, thread_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM sends WHERE thread_id = ? ORDER BY COALESCE(sent_at, scheduled_for)",
        (thread_id,),
    ).fetchall()

def list_sent_since(conn: sqlite3.Connection, since_iso: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM sends WHERE status = 'sent' AND sent_at >= ? ORDER BY sent_at",
        (since_iso,),
    ).fetchall()

def last_sent_for_thread(conn: sqlite3.Connection, thread_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM sends WHERE thread_id = ? AND status = 'sent' "
        "ORDER BY sent_at DESC LIMIT 1",
        (thread_id,),
    ).fetchone()
