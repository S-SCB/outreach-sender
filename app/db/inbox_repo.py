import sqlite3

def create(conn: sqlite3.Connection, *, account_email, kind, from_addr, subject,
           snippet, received_at, thread_id=None, body_html=None,
           matched_message_id=None) -> int:
    cur = conn.execute(
        """INSERT INTO inbox_messages
           (account_email, thread_id, kind, from_addr, subject, snippet,
            body_html, received_at, matched_message_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (account_email, thread_id, kind, from_addr, subject, snippet,
         body_html, received_at, matched_message_id),
    )
    conn.commit()
    return cur.lastrowid

def list_all(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM inbox_messages ORDER BY received_at DESC").fetchall()

def list_by_thread(conn: sqlite3.Connection, thread_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM inbox_messages WHERE thread_id = ? ORDER BY received_at",
        (thread_id,),
    ).fetchall()
