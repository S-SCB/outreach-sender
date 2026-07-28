import json
import sqlite3
from datetime import datetime

def create(conn: sqlite3.Connection, *, to_email, from_account, cadence_days: list[int],
           company=None, contact_label=None, cc_email=None, bcc_email=None,
           post_cadence_behavior="complete") -> int:
    now = datetime.now().isoformat()
    cur = conn.execute(
        """INSERT INTO threads
           (company, contact_label, to_email, cc_email, bcc_email, from_account,
            cadence_days, post_cadence_behavior, status, status_locked, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', 0, ?)""",
        (company, contact_label, to_email, cc_email, bcc_email, from_account,
         json.dumps(cadence_days), post_cadence_behavior, now),
    )
    conn.commit()
    return cur.lastrowid

def get(conn: sqlite3.Connection, thread_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM threads WHERE id = ?", (thread_id,)).fetchone()

def list_by_status(conn: sqlite3.Connection, status: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM threads WHERE status = ?", (status,)).fetchall()

def list_all(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM threads ORDER BY created_at DESC").fetchall()

def set_status(conn: sqlite3.Connection, thread_id: int, new_status: str,
               changed_by: str, reason: str, lock: bool = False) -> None:
    valid_statuses = {"active", "paused", "replied", "bounced", "completed"}
    if new_status not in valid_statuses:
        raise ValueError(f"Invalid status: {new_status!r}")
    row = get(conn, thread_id)
    if changed_by == "system" and row["status_locked"]:
        return
    now = datetime.now().isoformat()
    conn.execute(
        "UPDATE threads SET status = ?, status_locked = ? WHERE id = ?",
        (new_status, int(lock), thread_id),
    )
    conn.execute(
        """INSERT INTO thread_status_history
           (thread_id, old_status, new_status, changed_by, reason, changed_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (thread_id, row["status"], new_status, changed_by, reason, now),
    )
    conn.commit()

def update_cadence(conn: sqlite3.Connection, thread_id: int, new_cadence: list[int]) -> None:
    row = get(conn, thread_id)
    now = datetime.now().isoformat()
    conn.execute("UPDATE threads SET cadence_days = ? WHERE id = ?",
                 (json.dumps(new_cadence), thread_id))
    conn.execute(
        """INSERT INTO thread_cadence_history (thread_id, old_cadence, new_cadence, changed_at)
           VALUES (?, ?, ?, ?)""",
        (thread_id, row["cadence_days"], json.dumps(new_cadence), now),
    )
    conn.commit()

def status_history(conn: sqlite3.Connection, thread_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM thread_status_history WHERE thread_id = ? ORDER BY changed_at",
        (thread_id,),
    ).fetchall()
