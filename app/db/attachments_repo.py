import sqlite3
from datetime import datetime

def create(conn: sqlite3.Connection, *, owner_type, owner_id, filename,
           content_type, size_bytes, stored_path) -> int:
    cur = conn.execute(
        """INSERT INTO attachments
           (owner_type, owner_id, filename, content_type, size_bytes, stored_path, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (owner_type, owner_id, filename, content_type, size_bytes, stored_path,
         datetime.now().isoformat()),
    )
    conn.commit()
    return cur.lastrowid

def list_for(conn: sqlite3.Connection, owner_type: str, owner_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM attachments WHERE owner_type = ? AND owner_id = ?",
        (owner_type, owner_id),
    ).fetchall()
