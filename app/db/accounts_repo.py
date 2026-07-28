import sqlite3
from app.db import settings_repo

def create(conn: sqlite3.Connection, *, email, app_password, display_name, domain,
           smtp_host, smtp_port, imap_host, imap_port,
           warmup_started_on=None, daily_cap_override=None,
           hard_block_enabled=False, active=True) -> None:
    conn.execute(
        """INSERT INTO accounts
           (email, app_password, display_name, domain, smtp_host, smtp_port,
            imap_host, imap_port, warmup_started_on, daily_cap_override,
            hard_block_enabled, last_seen_uid, active)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
        (email, app_password, display_name, domain, smtp_host, smtp_port,
         imap_host, imap_port, warmup_started_on, daily_cap_override,
         int(hard_block_enabled), int(active)),
    )
    conn.commit()

def get(conn: sqlite3.Connection, email: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()

def list_active(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM accounts WHERE active = 1").fetchall()

def list_all(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM accounts").fetchall()

def update(conn: sqlite3.Connection, email: str, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE accounts SET {cols} WHERE email = ?", (*fields.values(), email))
    conn.commit()

def set_active(conn: sqlite3.Connection, email: str, active: bool) -> None:
    update(conn, email, active=int(active))

def effective_daily_cap(conn: sqlite3.Connection, email: str) -> int:
    row = get(conn, email)
    if row["daily_cap_override"] is not None:
        return row["daily_cap_override"]
    return settings_repo.get_default_daily_cap(conn)

def update_last_seen_uid(conn: sqlite3.Connection, email: str, uid: int) -> None:
    update(conn, email, last_seen_uid=uid)
