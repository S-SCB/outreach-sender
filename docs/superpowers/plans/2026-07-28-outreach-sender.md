# Outreach Sender (MVP) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the locally-run outreach tracker described in `docs/superpowers/specs/2026-07-28-outreach-sender-design.md`: paste-and-send/schedule compose with rich text + attachments, thread/cadence follow-up tracking, unified inbox with reply/bounce detection, domain stats, and a Claude-readable export.

**Architecture:** Single FastAPI process (`uvicorn app.main:app --reload`) with APScheduler running in-process, one SQLite file as the sole source of truth, raw `sqlite3` (no ORM), Jinja2 server-rendered templates, a vendored Quill.js for rich text (no build step). Code is layered `db/` → `services/` → `jobs/` / `web/` so scheduler/storage/DB can move to a hosted deployment later without a rewrite.

**Tech Stack:** Python 3.11+, FastAPI, Uvicorn, Jinja2, APScheduler, `sqlite3` (stdlib), `smtplib`/`imaplib`/`email` (stdlib), `bleach` (HTML sanitization), `pytest`.

## Global Constraints

- Single process, single SQLite file (`data/outreach.db`), no ORM — raw parameterized SQL only.
- No in-memory state that isn't reproducible from the DB — a restart must reproduce identical state.
- No Docker, no external services beyond the user's own Gmail accounts (SMTP+IMAP via App Passwords).
- No JS build step. Quill.js is vendored as static files; everything else is plain HTML/CSS/Jinja2.
- Module layout: `app/db/`, `app/services/`, `app/jobs/`, `app/storage/`, `app/email_sender/`, `app/web/` (spec §2.1). Attachments referenced by relative keys, never absolute local paths (spec §2.1).
- Jitter (±15–30 min) is computed once at scheduling time and folded directly into the stored `scheduled_for` (spec §4.1).
- `status_locked = 1` on a thread blocks all further automatic status changes; only a user action can unlock it (spec §4.3, §4.4).
- Seed defaults: `default_daily_cap = 20`, `scheduler_interval_minutes = 2`, `imap_poll_interval_minutes = 5` — all editable via the settings page (spec §6).
- Full data model exactly as specified in spec §3 (`settings`, `accounts`, `threads`, `thread_status_history`, `thread_cadence_history`, `sends`, `inbox_messages`, `attachments`).
- Bounce heuristic: sender local-part in `{mailer-daemon, postmaster}`, or `From` header containing "mail delivery subsystem" / "mail delivery system", or subject containing any of `{"undelivered mail returned to sender", "delivery status notification (failure)", "undeliverable", "failure notice", "returned mail"}` (case-insensitive substring match).
- Message threading: generate `Message-ID` via `email.utils.make_msgid()` on every send; follow-up sends on a thread set `In-Reply-To` / `References` to the thread's most recent prior `sends.message_id`, so Gmail threads correctly and incoming replies carry matchable headers.
- Datetimes: naive local time (the laptop's own timezone), stored as ISO-8601 strings in SQLite TEXT columns.

---

## Task 1: Project scaffold, config, DB schema + connection

**Files:**
- Create: `requirements.txt`
- Create: `app/__init__.py`
- Create: `app/config.py`
- Create: `app/db/__init__.py`
- Create: `app/db/schema.sql`
- Create: `app/db/connection.py`
- Create: `.gitignore`
- Test: `tests/test_db_connection.py`
- Test: `tests/conftest.py`

**Interfaces:**
- Produces: `app.config.Settings` (dataclass) with fields `db_path: str`, `attachments_dir: str`, `exports_dir: str`, all read from env vars with local defaults (`DB_PATH=data/outreach.db`, `ATTACHMENTS_DIR=data/attachments`, `EXPORTS_DIR=exports`).
- Produces: `app.db.connection.get_connection(db_path: str) -> sqlite3.Connection` (row_factory = `sqlite3.Row`, foreign_keys pragma ON).
- Produces: `app.db.connection.init_db(conn: sqlite3.Connection) -> None` (executes `schema.sql`).

- [ ] **Step 1: Write `requirements.txt`**

```
fastapi
uvicorn[standard]
jinja2
apscheduler
python-multipart
bleach
pytest
```

- [ ] **Step 2: Write `.gitignore`**

```
data/
exports/
__pycache__/
*.pyc
.venv/
```

- [ ] **Step 3: Write the failing test for connection + schema init**

```python
# tests/conftest.py
import sqlite3
import pytest
from app.db.connection import init_db

@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    yield conn
    conn.close()
```

```python
# tests/test_db_connection.py
def test_init_db_creates_all_tables(db):
    tables = {row["name"] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}
    expected = {
        "settings", "accounts", "threads", "thread_status_history",
        "thread_cadence_history", "sends", "inbox_messages", "attachments",
    }
    assert expected.issubset(tables)

def test_init_db_seeds_default_settings(db):
    row = db.execute(
        "SELECT value FROM settings WHERE key = 'default_daily_cap'"
    ).fetchone()
    assert row["value"] == "20"
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `pytest tests/test_db_connection.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'app.db.connection'`)

- [ ] **Step 5: Write `app/db/schema.sql`**

```sql
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS accounts (
  email TEXT PRIMARY KEY,
  app_password TEXT NOT NULL,
  display_name TEXT,
  domain TEXT NOT NULL,
  smtp_host TEXT NOT NULL,
  smtp_port INTEGER NOT NULL,
  imap_host TEXT NOT NULL,
  imap_port INTEGER NOT NULL,
  warmup_started_on TEXT,
  daily_cap_override INTEGER,
  hard_block_enabled INTEGER NOT NULL DEFAULT 0,
  last_seen_uid INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS threads (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company TEXT,
  contact_label TEXT,
  to_email TEXT NOT NULL,
  cc_email TEXT,
  bcc_email TEXT,
  from_account TEXT NOT NULL REFERENCES accounts(email),
  cadence_days TEXT NOT NULL DEFAULT '[]',
  post_cadence_behavior TEXT NOT NULL DEFAULT 'complete',
  status TEXT NOT NULL DEFAULT 'active',
  status_locked INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS thread_status_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL REFERENCES threads(id),
  old_status TEXT,
  new_status TEXT NOT NULL,
  changed_by TEXT NOT NULL,
  reason TEXT,
  changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS thread_cadence_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL REFERENCES threads(id),
  old_cadence TEXT,
  new_cadence TEXT NOT NULL,
  changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sends (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER REFERENCES threads(id),
  to_email TEXT NOT NULL,
  cc_email TEXT,
  bcc_email TEXT,
  from_account TEXT NOT NULL REFERENCES accounts(email),
  subject TEXT NOT NULL,
  body_html TEXT,
  body_text TEXT,
  scheduled_for TEXT,
  jitter_applied_minutes INTEGER NOT NULL DEFAULT 0,
  sent_at TEXT,
  message_id TEXT,
  status TEXT NOT NULL DEFAULT 'scheduled',
  in_reply_to TEXT
);

CREATE TABLE IF NOT EXISTS inbox_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_email TEXT NOT NULL REFERENCES accounts(email),
  thread_id INTEGER REFERENCES threads(id),
  kind TEXT NOT NULL,
  from_addr TEXT,
  subject TEXT,
  snippet TEXT,
  body_html TEXT,
  received_at TEXT NOT NULL,
  matched_message_id TEXT
);

CREATE TABLE IF NOT EXISTS attachments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_type TEXT NOT NULL,
  owner_id INTEGER NOT NULL,
  filename TEXT NOT NULL,
  content_type TEXT,
  size_bytes INTEGER,
  stored_path TEXT NOT NULL,
  created_at TEXT NOT NULL
);

INSERT OR IGNORE INTO settings (key, value) VALUES ('default_daily_cap', '20');
INSERT OR IGNORE INTO settings (key, value) VALUES ('scheduler_interval_minutes', '2');
INSERT OR IGNORE INTO settings (key, value) VALUES ('imap_poll_interval_minutes', '5');
```

- [ ] **Step 6: Write `app/config.py`**

```python
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    db_path: str
    attachments_dir: str
    exports_dir: str

def get_settings() -> Settings:
    return Settings(
        db_path=os.environ.get("DB_PATH", "data/outreach.db"),
        attachments_dir=os.environ.get("ATTACHMENTS_DIR", "data/attachments"),
        exports_dir=os.environ.get("EXPORTS_DIR", "exports"),
    )
```

- [ ] **Step 7: Write `app/db/connection.py`**

```python
import sqlite3
from pathlib import Path

_SCHEMA_PATH = Path(__file__).parent / "schema.sql"

def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA_PATH.read_text())
    conn.commit()

def get_connection(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    return conn
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `pytest tests/test_db_connection.py -v`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add requirements.txt .gitignore app/config.py app/db tests/conftest.py tests/test_db_connection.py
git commit -m "Add project scaffold, config, and DB schema/connection"
```

---

## Task 2: Settings and accounts repositories

**Files:**
- Create: `app/db/settings_repo.py`
- Create: `app/db/accounts_repo.py`
- Test: `tests/test_settings_repo.py`
- Test: `tests/test_accounts_repo.py`

**Interfaces:**
- Consumes: `db` fixture from Task 1's `conftest.py`.
- Produces: `settings_repo.get(conn, key: str, default: str | None = None) -> str | None`, `settings_repo.set(conn, key: str, value: str) -> None`, `settings_repo.get_default_daily_cap(conn) -> int`.
- Produces: `accounts_repo.create(conn, **fields) -> None`, `accounts_repo.list_active(conn) -> list[sqlite3.Row]`, `accounts_repo.get(conn, email: str) -> sqlite3.Row | None`, `accounts_repo.update(conn, email: str, **fields) -> None`, `accounts_repo.set_active(conn, email: str, active: bool) -> None`, `accounts_repo.effective_daily_cap(conn, email: str) -> int`, `accounts_repo.update_last_seen_uid(conn, email: str, uid: int) -> None`.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_settings_repo.py
from app.db import settings_repo

def test_get_returns_seeded_default(db):
    assert settings_repo.get(db, "default_daily_cap") == "20"

def test_set_overwrites_value(db):
    settings_repo.set(db, "default_daily_cap", "35")
    assert settings_repo.get(db, "default_daily_cap") == "35"

def test_get_default_daily_cap_as_int(db):
    assert settings_repo.get_default_daily_cap(db) == 20
```

```python
# tests/test_accounts_repo.py
from app.db import accounts_repo

def make_account(email="a@gmail.com", **overrides):
    fields = dict(
        email=email, app_password="x", display_name="A", domain="gmail.com",
        smtp_host="smtp.gmail.com", smtp_port=587, imap_host="imap.gmail.com",
        imap_port=993,
    )
    fields.update(overrides)
    return fields

def test_create_and_get(db):
    accounts_repo.create(db, **make_account())
    row = accounts_repo.get(db, "a@gmail.com")
    assert row["domain"] == "gmail.com"
    assert row["active"] == 1

def test_list_active_excludes_inactive(db):
    accounts_repo.create(db, **make_account("a@gmail.com"))
    accounts_repo.create(db, **make_account("b@gmail.com"))
    accounts_repo.set_active(db, "b@gmail.com", False)
    emails = {row["email"] for row in accounts_repo.list_active(db)}
    assert emails == {"a@gmail.com"}

def test_effective_daily_cap_falls_back_to_default(db):
    accounts_repo.create(db, **make_account())
    assert accounts_repo.effective_daily_cap(db, "a@gmail.com") == 20

def test_effective_daily_cap_uses_override(db):
    accounts_repo.create(db, **make_account(daily_cap_override=5))
    assert accounts_repo.effective_daily_cap(db, "a@gmail.com") == 5

def test_update_last_seen_uid(db):
    accounts_repo.create(db, **make_account())
    accounts_repo.update_last_seen_uid(db, "a@gmail.com", 42)
    assert accounts_repo.get(db, "a@gmail.com")["last_seen_uid"] == 42
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_settings_repo.py tests/test_accounts_repo.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/db/settings_repo.py`**

```python
import sqlite3

def get(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default

def set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()

def get_default_daily_cap(conn: sqlite3.Connection) -> int:
    return int(get(conn, "default_daily_cap", "20"))
```

- [ ] **Step 4: Write `app/db/accounts_repo.py`**

```python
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
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_settings_repo.py tests/test_accounts_repo.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add app/db/settings_repo.py app/db/accounts_repo.py tests/test_settings_repo.py tests/test_accounts_repo.py
git commit -m "Add settings and accounts repositories"
```

---

## Task 3: Threads repository + status/cadence history

**Files:**
- Create: `app/db/threads_repo.py`
- Test: `tests/test_threads_repo.py`

**Interfaces:**
- Consumes: `db` fixture.
- Produces: `threads_repo.create(conn, *, to_email, from_account, cadence_days: list[int], company=None, contact_label=None, cc_email=None, bcc_email=None, post_cadence_behavior="complete") -> int` (returns new thread id).
- Produces: `threads_repo.get(conn, thread_id) -> sqlite3.Row | None`, `threads_repo.list_by_status(conn, status: str) -> list[sqlite3.Row]`, `threads_repo.list_all(conn) -> list[sqlite3.Row]`.
- Produces: `threads_repo.set_status(conn, thread_id, new_status: str, changed_by: str, reason: str, lock: bool = False) -> None` — no-ops (does nothing) if the thread is currently `status_locked` and `changed_by == "system"`; always applies (and can set/clear the lock) when `changed_by == "user"`.
- Produces: `threads_repo.update_cadence(conn, thread_id, new_cadence: list[int]) -> None` (also writes `thread_cadence_history`).
- Produces: `threads_repo.status_history(conn, thread_id) -> list[sqlite3.Row]`.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_threads_repo.py
import json
from app.db import threads_repo, accounts_repo
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_create_and_get(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5, 11, 18])
    row = threads_repo.get(db, tid)
    assert json.loads(row["cadence_days"]) == [5, 11, 18]
    assert row["status"] == "active"
    assert row["status_locked"] == 0

def test_set_status_system_writes_history(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    threads_repo.set_status(db, tid, "replied", changed_by="system",
                             reason="IMAP match", lock=True)
    row = threads_repo.get(db, tid)
    assert row["status"] == "replied"
    assert row["status_locked"] == 1
    history = threads_repo.status_history(db, tid)
    assert history[-1]["new_status"] == "replied"
    assert history[-1]["changed_by"] == "system"

def test_set_status_system_blocked_when_locked(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    threads_repo.set_status(db, tid, "bounced", changed_by="user",
                             reason="manual", lock=True)
    threads_repo.set_status(db, tid, "replied", changed_by="system", reason="IMAP match")
    row = threads_repo.get(db, tid)
    assert row["status"] == "bounced"  # unchanged, still locked

def test_set_status_user_can_override_lock(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    threads_repo.set_status(db, tid, "bounced", changed_by="user", reason="manual", lock=True)
    threads_repo.set_status(db, tid, "active", changed_by="user", reason="undo", lock=False)
    row = threads_repo.get(db, tid)
    assert row["status"] == "active"
    assert row["status_locked"] == 0

def test_update_cadence_writes_history(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5, 11])
    threads_repo.update_cadence(db, tid, [5, 11, 18])
    row = threads_repo.get(db, tid)
    assert json.loads(row["cadence_days"]) == [5, 11, 18]

def test_list_by_status(db):
    setup_account(db)
    tid1 = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    threads_repo.create(db, to_email="z@y.com", from_account="a@gmail.com", cadence_days=[5])
    threads_repo.set_status(db, tid1, "completed", changed_by="system", reason="cadence done")
    active = [r["id"] for r in threads_repo.list_by_status(db, "active")]
    assert tid1 not in active
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_threads_repo.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/db/threads_repo.py`**

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_threads_repo.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/db/threads_repo.py tests/test_threads_repo.py
git commit -m "Add threads repository with status/cadence history"
```

---

## Task 4: Sends, inbox_messages, and attachments repositories

**Files:**
- Create: `app/db/sends_repo.py`
- Create: `app/db/inbox_repo.py`
- Create: `app/db/attachments_repo.py`
- Test: `tests/test_sends_repo.py`
- Test: `tests/test_inbox_repo.py`
- Test: `tests/test_attachments_repo.py`

**Interfaces:**
- Consumes: `db` fixture, `accounts_repo.create`, `threads_repo.create`.
- Produces: `sends_repo.create(conn, *, to_email, from_account, subject, body_html=None, body_text=None, thread_id=None, cc_email=None, bcc_email=None, scheduled_for=None, jitter_applied_minutes=0, status="scheduled", message_id=None, in_reply_to=None) -> int`.
- Produces: `sends_repo.get(conn, send_id) -> sqlite3.Row | None`, `sends_repo.update(conn, send_id, **fields) -> None`, `sends_repo.due_now(conn, now_iso: str) -> list[sqlite3.Row]` (status='scheduled' AND scheduled_for <= now_iso), `sends_repo.mark_sent(conn, send_id, message_id, sent_at_iso) -> None`, `sends_repo.mark_failed(conn, send_id) -> None`, `sends_repo.cancel_scheduled_for_thread(conn, thread_id) -> None` (sets status='skipped' for all scheduled sends on the thread), `sends_repo.list_scheduled(conn) -> list[sqlite3.Row]`, `sends_repo.list_by_thread(conn, thread_id) -> list[sqlite3.Row]`, `sends_repo.list_sent_since(conn, since_iso: str) -> list[sqlite3.Row]`, `sends_repo.last_sent_for_thread(conn, thread_id) -> sqlite3.Row | None`.
- Produces: `inbox_repo.create(conn, *, account_email, kind, from_addr, subject, snippet, received_at, thread_id=None, body_html=None, matched_message_id=None) -> int`, `inbox_repo.list_all(conn) -> list[sqlite3.Row]` (newest first), `inbox_repo.list_by_thread(conn, thread_id) -> list[sqlite3.Row]`.
- Produces: `attachments_repo.create(conn, *, owner_type, owner_id, filename, content_type, size_bytes, stored_path) -> int`, `attachments_repo.list_for(conn, owner_type, owner_id) -> list[sqlite3.Row]`.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_sends_repo.py
from datetime import datetime, timedelta
from app.db import sends_repo, accounts_repo
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_create_and_get(db):
    setup_account(db)
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Hi", body_text="hello", status="sent")
    row = sends_repo.get(db, sid)
    assert row["subject"] == "Hi"
    assert row["status"] == "sent"

def test_due_now_filters_by_time_and_status(db):
    setup_account(db)
    past = (datetime.now() - timedelta(minutes=1)).isoformat()
    future = (datetime.now() + timedelta(hours=1)).isoformat()
    due_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                subject="Due", scheduled_for=past, status="scheduled")
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                       subject="Future", scheduled_for=future, status="scheduled")
    due = sends_repo.due_now(db, datetime.now().isoformat())
    assert [r["id"] for r in due] == [due_id]

def test_mark_sent_updates_status_and_message_id(db):
    setup_account(db)
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.mark_sent(db, sid, "<abc@mail>", datetime.now().isoformat())
    row = sends_repo.get(db, sid)
    assert row["status"] == "sent"
    assert row["message_id"] == "<abc@mail>"

def test_mark_failed(db):
    setup_account(db)
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.mark_failed(db, sid)
    assert sends_repo.get(db, sid)["status"] == "failed"

def test_cancel_scheduled_for_thread(db):
    setup_account(db)
    from app.db import threads_repo
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Followup", thread_id=tid, status="scheduled")
    sends_repo.cancel_scheduled_for_thread(db, tid)
    assert sends_repo.get(db, sid)["status"] == "skipped"

def test_list_sent_since(db):
    setup_account(db)
    old = (datetime.now() - timedelta(days=10)).isoformat()
    recent_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                   subject="Recent", status="sent",
                                   scheduled_for=None)
    sends_repo.update(db, recent_id, sent_at=datetime.now().isoformat())
    old_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                subject="Old", status="sent")
    sends_repo.update(db, old_id, sent_at=old)
    since = (datetime.now() - timedelta(days=1)).isoformat()
    ids = [r["id"] for r in sends_repo.list_sent_since(db, since)]
    assert ids == [recent_id]
```

```python
# tests/test_inbox_repo.py
from datetime import datetime
from app.db import inbox_repo, accounts_repo
from tests.test_accounts_repo import make_account

def test_create_and_list_all(db):
    accounts_repo.create(db, **make_account())
    inbox_repo.create(db, account_email="a@gmail.com", kind="reply", from_addr="x@y.com",
                       subject="Re: Hi", snippet="thanks", received_at=datetime.now().isoformat())
    rows = inbox_repo.list_all(db)
    assert len(rows) == 1
    assert rows[0]["kind"] == "reply"

def test_list_by_thread(db):
    accounts_repo.create(db, **make_account())
    from app.db import threads_repo
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    inbox_repo.create(db, account_email="a@gmail.com", kind="reply", from_addr="x@y.com",
                       subject="Re: Hi", snippet="thanks", received_at=datetime.now().isoformat(),
                       thread_id=tid)
    assert len(inbox_repo.list_by_thread(db, tid)) == 1
```

```python
# tests/test_attachments_repo.py
from datetime import datetime
from app.db import attachments_repo, accounts_repo, sends_repo
from tests.test_accounts_repo import make_account

def test_create_and_list_for(db):
    accounts_repo.create(db, **make_account())
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    attachments_repo.create(db, owner_type="send", owner_id=sid, filename="resume.pdf",
                             content_type="application/pdf", size_bytes=1234,
                             stored_path=f"send_{sid}/resume.pdf")
    rows = attachments_repo.list_for(db, "send", sid)
    assert len(rows) == 1
    assert rows[0]["filename"] == "resume.pdf"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_sends_repo.py tests/test_inbox_repo.py tests/test_attachments_repo.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/db/sends_repo.py`**

```python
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
```

- [ ] **Step 4: Write `app/db/inbox_repo.py`**

```python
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
```

- [ ] **Step 5: Write `app/db/attachments_repo.py`**

```python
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
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_sends_repo.py tests/test_inbox_repo.py tests/test_attachments_repo.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/db/sends_repo.py app/db/inbox_repo.py app/db/attachments_repo.py tests/test_sends_repo.py tests/test_inbox_repo.py tests/test_attachments_repo.py
git commit -m "Add sends, inbox, and attachments repositories"
```

---

## Task 5: Jitter, cadence due-date, and daily-cap services

**Files:**
- Create: `app/services/jitter.py`
- Create: `app/services/cadence.py`
- Create: `app/services/caps.py`
- Test: `tests/test_jitter.py`
- Test: `tests/test_cadence.py`
- Test: `tests/test_caps.py`

**Interfaces:**
- Consumes: `db` fixture, `threads_repo`, `sends_repo`, `accounts_repo`.
- Produces: `jitter.apply_jitter(base_time: datetime, rng: random.Random | None = None) -> tuple[datetime, int]` returns `(jittered_time, minutes_applied)` where `minutes_applied` is in `[-30, 30]` and never `0`'s sign ambiguous (uses inclusive random int in `[-30, -15] ∪ [15, 30]`).
- Produces: `cadence.due_steps(conn, as_of: datetime) -> list[dict]` — for every `active` thread, for every cadence day without a covering `sends` row (scheduled or sent) for that step, if `created_at + day <= as_of`, yields `{"thread_id", "company", "contact_label", "to_email", "from_account", "cadence_day", "days_since_last_send", "due_date"}`.
- Produces: `cadence.due_today(conn, as_of=None) -> list[dict]`, `cadence.due_this_week(conn, as_of=None) -> list[dict]`.
- Produces: `cadence.apply_post_cadence_behavior(conn, as_of=None) -> int` — for every `active` thread where every cadence day has a **sent** `sends` row (cadence fully worked, not merely scheduled): if `post_cadence_behavior == "complete"`, calls `threads_repo.set_status(conn, thread_id, "completed", changed_by="system", reason="cadence finished")`; if `"keep_active"` or `"manual_task"`, no status change (both stay `active` — `"manual_task"` is distinguished later by `cadence.needs_manual_followup`, not by a new status value, since the spec's status enum is fixed to active/paused/replied/bounced/completed). Returns count of threads marked completed.
- Produces: `cadence.needs_manual_followup(conn) -> list[dict]` — active threads with `post_cadence_behavior == "manual_task"` whose cadence is fully sent (same "every day covered by a sent row" check) — surfaced on the dashboard as an undated "needs attention" entry, distinct from the dated `due_today`/`due_this_week` lists.
- Produces: `caps.check(conn, account_email: str) -> dict` returns `{"sent_today": int, "cap": int, "over_cap": bool, "hard_blocked": bool}` where `hard_blocked` is `True` only if `over_cap` and the account's `hard_block_enabled` is set.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_jitter.py
import random
from datetime import datetime, timedelta
from app.services.jitter import apply_jitter

def test_jitter_within_bounds_both_directions():
    base = datetime(2026, 1, 1, 9, 0, 0)
    seen_signs = set()
    for seed in range(50):
        jittered, minutes = apply_jitter(base, rng=random.Random(seed))
        assert 15 <= abs(minutes) <= 30
        assert jittered == base + timedelta(minutes=minutes)
        seen_signs.add(minutes > 0)
    assert seen_signs == {True, False}
```

```python
# tests/test_cadence.py
from datetime import datetime, timedelta
from app.db import accounts_repo, threads_repo, sends_repo
from app.services import cadence
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_due_today_includes_step_with_no_send_yet(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=5)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5, 11])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    due = cadence.due_today(db, as_of=datetime.now())
    assert any(d["thread_id"] == tid and d["cadence_day"] == 5 for d in due)

def test_due_excludes_step_already_scheduled(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=5)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                       thread_id=tid, status="scheduled",
                       scheduled_for=datetime.now().isoformat())
    due = cadence.due_today(db, as_of=datetime.now())
    assert not any(d["thread_id"] == tid for d in due)

def test_due_excludes_non_active_threads(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=5)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    threads_repo.set_status(db, tid, "replied", changed_by="system", reason="test", lock=True)
    due = cadence.due_today(db, as_of=datetime.now())
    assert not any(d["thread_id"] == tid for d in due)

def test_apply_post_cadence_behavior_completes_thread_when_all_steps_sent(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="complete")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                       thread_id=tid, status="sent",
                       sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    count = cadence.apply_post_cadence_behavior(db, as_of=datetime.now())
    assert count == 1
    assert threads_repo.get(db, tid)["status"] == "completed"

def test_apply_post_cadence_behavior_leaves_keep_active_untouched(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="keep_active")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                       thread_id=tid, status="sent",
                       sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    cadence.apply_post_cadence_behavior(db, as_of=datetime.now())
    assert threads_repo.get(db, tid)["status"] == "active"

def test_needs_manual_followup_lists_manual_task_threads_with_cadence_done(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="manual_task")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                       thread_id=tid, status="sent",
                       sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    results = cadence.needs_manual_followup(db)
    assert any(r["thread_id"] == tid for r in results)

def test_due_this_week_includes_further_out_step(db):
    setup_account(db)
    created = datetime.now() - timedelta(days=3)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    db.commit()
    assert any(d["thread_id"] == tid for d in cadence.due_this_week(db, as_of=datetime.now()))
    assert not any(d["thread_id"] == tid for d in cadence.due_today(db, as_of=datetime.now()))
```

```python
# tests/test_caps.py
from datetime import datetime
from app.db import accounts_repo, sends_repo
from app.services import caps
from tests.test_accounts_repo import make_account

def test_check_under_cap(db):
    accounts_repo.create(db, **make_account())
    result = caps.check(db, "a@gmail.com")
    assert result == {"sent_today": 0, "cap": 20, "over_cap": False, "hard_blocked": False}

def test_check_over_cap_warns_without_hard_block(db):
    accounts_repo.create(db, **make_account(daily_cap_override=1))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.update(db, sid, status="sent", sent_at=datetime.now().isoformat())
    sid2 = sends_repo.create(db, to_email="y@y.com", from_account="a@gmail.com", subject="Hi2")
    sends_repo.update(db, sid2, status="sent", sent_at=datetime.now().isoformat())
    result = caps.check(db, "a@gmail.com")
    assert result["over_cap"] is True
    assert result["hard_blocked"] is False

def test_check_hard_blocked_when_enabled(db):
    accounts_repo.create(db, **make_account(daily_cap_override=1, hard_block_enabled=True))
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi")
    sends_repo.update(db, sid, status="sent", sent_at=datetime.now().isoformat())
    sid2 = sends_repo.create(db, to_email="y@y.com", from_account="a@gmail.com", subject="Hi2")
    sends_repo.update(db, sid2, status="sent", sent_at=datetime.now().isoformat())
    assert caps.check(db, "a@gmail.com")["hard_blocked"] is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_jitter.py tests/test_cadence.py tests/test_caps.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/services/jitter.py`**

```python
import random
from datetime import datetime, timedelta

def apply_jitter(base_time: datetime, rng: random.Random | None = None) -> tuple[datetime, int]:
    rng = rng or random
    minutes = rng.randint(15, 30)
    if rng.random() < 0.5:
        minutes = -minutes
    return base_time + timedelta(minutes=minutes), minutes
```

- [ ] **Step 4: Write `app/services/cadence.py`**

```python
import json
from datetime import datetime, timedelta
from app.db import threads_repo, sends_repo

def _covered_days(conn, thread_id: int) -> set[int]:
    thread = threads_repo.get(conn, thread_id)
    created_at = datetime.fromisoformat(thread["created_at"])
    covered = set()
    for send in sends_repo.list_by_thread(conn, thread_id):
        if send["status"] in ("scheduled", "sent"):
            ref = send["sent_at"] or send["scheduled_for"]
            if ref:
                day = (datetime.fromisoformat(ref) - created_at).days
                covered.add(day)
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
            if any(abs(day - c) == 0 for c in covered):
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
    return [d for d in due_steps(conn, as_of) if d["due_date"].date() == as_of.date()]

def due_this_week(conn, as_of: datetime | None = None) -> list[dict]:
    as_of = as_of or datetime.now()
    week_end = as_of + timedelta(days=7)
    return [d for d in due_steps(conn, week_end) if d["due_date"] <= week_end]

def _cadence_fully_sent(conn, thread) -> bool:
    created_at = datetime.fromisoformat(thread["created_at"])
    sent_days = set()
    for send in sends_repo.list_by_thread(conn, thread["id"]):
        if send["status"] == "sent" and send["sent_at"]:
            sent_days.add((datetime.fromisoformat(send["sent_at"]) - created_at).days)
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
```

- [ ] **Step 5: Write `app/services/caps.py`**

```python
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
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_jitter.py tests/test_cadence.py tests/test_caps.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/services/jitter.py app/services/cadence.py app/services/caps.py tests/test_jitter.py tests/test_cadence.py tests/test_caps.py
git commit -m "Add jitter, cadence due-date, and daily-cap services"
```

---

## Task 6: Attachment file storage

**Files:**
- Create: `app/storage/files.py`
- Test: `tests/test_storage_files.py`

**Interfaces:**
- Produces: `files.save(base_dir: str, owner_type: str, owner_id: int, filename: str, content: bytes) -> str` — writes to `{base_dir}/{owner_type}/{owner_id}/{filename}`, returns the **relative** stored path (`{owner_type}/{owner_id}/{filename}`) to be persisted in `attachments.stored_path` (never an absolute path, per Global Constraints).
- Produces: `files.read(base_dir: str, stored_path: str) -> bytes`.
- Produces: `files.resolve_path(base_dir: str, stored_path: str) -> Path`.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_storage_files.py
from app.storage import files

def test_save_writes_file_and_returns_relative_path(tmp_path):
    rel = files.save(str(tmp_path), "send", 3, "resume.pdf", b"%PDF-1.4 fake")
    assert rel == "send/3/resume.pdf"
    assert (tmp_path / rel).read_bytes() == b"%PDF-1.4 fake"

def test_read_returns_bytes(tmp_path):
    rel = files.save(str(tmp_path), "send", 3, "resume.pdf", b"content")
    assert files.read(str(tmp_path), rel) == b"content"

def test_resolve_path(tmp_path):
    rel = files.save(str(tmp_path), "send", 3, "resume.pdf", b"content")
    resolved = files.resolve_path(str(tmp_path), rel)
    assert resolved.exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_storage_files.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/storage/files.py`**

```python
from pathlib import Path

def save(base_dir: str, owner_type: str, owner_id: int, filename: str, content: bytes) -> str:
    rel_path = f"{owner_type}/{owner_id}/{filename}"
    full_path = Path(base_dir) / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_bytes(content)
    return rel_path

def resolve_path(base_dir: str, stored_path: str) -> Path:
    return Path(base_dir) / stored_path

def read(base_dir: str, stored_path: str) -> bytes:
    return resolve_path(base_dir, stored_path).read_bytes()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_storage_files.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/storage/files.py tests/test_storage_files.py
git commit -m "Add local attachment file storage"
```

---

## Task 7: Reply/bounce matching, domain stats, and export services

**Files:**
- Create: `app/services/matching.py`
- Create: `app/services/domain_stats.py`
- Create: `app/services/export.py`
- Test: `tests/test_matching.py`
- Test: `tests/test_domain_stats.py`
- Test: `tests/test_export.py`

**Interfaces:**
- Consumes: `app/storage/files.py` from Task 6 (`files.save`).
- Produces: `matching.classify_kind(from_addr: str, subject: str) -> str` returns `"bounce"` or `"reply"` using the bounce heuristic from Global Constraints.
- Produces: `matching.find_matching_send(conn, in_reply_to: str | None, references: str | None) -> sqlite3.Row | None` — looks up a `sends` row whose `message_id` appears in `in_reply_to` or the `references` header string.
- Produces: `matching.process_incoming(conn, *, account_email, from_addr, subject, snippet, body_html, received_at, in_reply_to, references, attachments_base_dir: str, attachments=()) -> dict` — full pipeline: classify kind, find matching send (→ thread_id), insert `inbox_messages` row, save each `(filename, content, content_type)` in `attachments` via `files.save(attachments_base_dir, "inbox_message", inbox_id, filename, content)` + `attachments_repo.create(...)`, and if matched: set thread status (`"bounced"` or `"replied"`, `changed_by="system"`, `lock=True`) and cancel scheduled sends on that thread. Returns `{"id": inbox_id, "thread_id": ..., "kind": ...}`.
- Produces: `domain_stats.summary(conn, as_of=None) -> dict` returns `{"by_account": [{"email","domain","today","week","all_time"}], "by_domain": [{"domain","today","week","all_time"}]}`.
- Produces: `export.build_markdown(conn, as_of=None) -> str` renders the four sections from spec §8.
- Produces: `export.write_export(conn, exports_dir: str, as_of=None) -> str` (writes the file, returns the path).

- [ ] **Step 1: Write failing tests**

```python
# tests/test_matching.py
from datetime import datetime
from app.db import accounts_repo, threads_repo, sends_repo, attachments_repo
from app.services import matching
from tests.test_accounts_repo import make_account

def setup_account(db):
    accounts_repo.create(db, **make_account())

def test_classify_kind_bounce_by_sender():
    assert matching.classify_kind("mailer-daemon@gmail.com", "Failure") == "bounce"

def test_classify_kind_bounce_by_subject():
    assert matching.classify_kind("someone@x.com", "Undelivered Mail Returned to Sender") == "bounce"

def test_classify_kind_reply_otherwise():
    assert matching.classify_kind("someone@x.com", "Re: Hello") == "reply"

def test_find_matching_send_via_in_reply_to(db):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi",
                             thread_id=tid, status="sent", message_id="<abc@mail>")
    row = matching.find_matching_send(db, in_reply_to="<abc@mail>", references=None)
    assert row["id"] == sid

def test_process_incoming_reply_locks_thread_and_cancels_followups(db, tmp_path):
    setup_account(db)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", cadence_days=[5])
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi",
                       thread_id=tid, status="sent", message_id="<abc@mail>")
    followup_id = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                                     subject="F/U", thread_id=tid, status="scheduled",
                                     scheduled_for=datetime.now().isoformat())
    result = matching.process_incoming(
        db, account_email="a@gmail.com", from_addr="x@y.com", subject="Re: Hi",
        snippet="thanks", body_html="<p>thanks</p>", received_at=datetime.now().isoformat(),
        in_reply_to="<abc@mail>", references=None, attachments_base_dir=str(tmp_path),
    )
    assert result["thread_id"] == tid
    thread = threads_repo.get(db, tid)
    assert thread["status"] == "replied"
    assert thread["status_locked"] == 1
    assert sends_repo.get(db, followup_id)["status"] == "skipped"

def test_process_incoming_unmatched_is_recorded_as_other(db, tmp_path):
    setup_account(db)
    result = matching.process_incoming(
        db, account_email="a@gmail.com", from_addr="random@x.com", subject="Hello",
        snippet="hi", body_html=None, received_at=datetime.now().isoformat(),
        in_reply_to=None, references=None, attachments_base_dir=str(tmp_path),
    )
    assert result["thread_id"] is None
    assert result["kind"] == "other"

def test_process_incoming_stores_attachments(db, tmp_path):
    setup_account(db)
    result = matching.process_incoming(
        db, account_email="a@gmail.com", from_addr="x@y.com", subject="My resume",
        snippet="see attached", body_html=None, received_at=datetime.now().isoformat(),
        in_reply_to=None, references=None, attachments_base_dir=str(tmp_path),
        attachments=[("resume.pdf", b"%PDF-1.4 fake", "application/pdf")],
    )
    stored = attachments_repo.list_for(db, "inbox_message", result["id"])
    assert len(stored) == 1
    assert stored[0]["filename"] == "resume.pdf"
    assert (tmp_path / stored[0]["stored_path"]).read_bytes() == b"%PDF-1.4 fake"
```

```python
# tests/test_domain_stats.py
from datetime import datetime, timedelta
from app.db import accounts_repo, sends_repo
from app.services import domain_stats
from tests.test_accounts_repo import make_account

def test_summary_totals_by_account_and_domain(db):
    accounts_repo.create(db, **make_account("a@gmail.com", domain="gmail.com"))
    accounts_repo.create(db, **make_account("b@baij.co.in", domain="baij.co.in"))
    for email in ("a@gmail.com", "a@gmail.com", "b@baij.co.in"):
        sid = sends_repo.create(db, to_email="x@y.com", from_account=email, subject="Hi")
        sends_repo.update(db, sid, status="sent", sent_at=datetime.now().isoformat())
    result = domain_stats.summary(db)
    by_email = {r["email"]: r["today"] for r in result["by_account"]}
    assert by_email["a@gmail.com"] == 2
    assert by_email["b@baij.co.in"] == 1
    by_domain = {r["domain"]: r["today"] for r in result["by_domain"]}
    assert by_domain["gmail.com"] == 2
```

```python
# tests/test_export.py
from app.db import accounts_repo, sends_repo
from app.services import export
from tests.test_accounts_repo import make_account

def test_build_markdown_contains_all_sections(db):
    accounts_repo.create(db, **make_account())
    md = export.build_markdown(db)
    assert "# Outreach Status Export" in md
    assert "## Upcoming Scheduled Sends" in md
    assert "## Due Follow-ups" in md
    assert "## Domain Send Counts" in md
    assert "## Recent Replies/Bounces" in md

def test_write_export_creates_file(db, tmp_path):
    accounts_repo.create(db, **make_account())
    path = export.write_export(db, str(tmp_path))
    from pathlib import Path
    assert Path(path).exists()
    assert Path(path).read_text().startswith("# Outreach Status Export")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_matching.py tests/test_domain_stats.py tests/test_export.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/services/matching.py`**

```python
from app.db import sends_repo, threads_repo, inbox_repo, attachments_repo
from app.storage import files

_BOUNCE_SENDERS = {"mailer-daemon", "postmaster"}
_BOUNCE_FROM_SUBSTRINGS = ("mail delivery subsystem", "mail delivery system")
_BOUNCE_SUBJECT_SUBSTRINGS = (
    "undelivered mail returned to sender",
    "delivery status notification (failure)",
    "undeliverable",
    "failure notice",
    "returned mail",
)

def classify_kind(from_addr: str, subject: str) -> str:
    from_lower = (from_addr or "").lower()
    subject_lower = (subject or "").lower()
    local_part = from_lower.split("@")[0]
    if local_part in _BOUNCE_SENDERS:
        return "bounce"
    if any(s in from_lower for s in _BOUNCE_FROM_SUBSTRINGS):
        return "bounce"
    if any(s in subject_lower for s in _BOUNCE_SUBJECT_SUBSTRINGS):
        return "bounce"
    return "reply"

def find_matching_send(conn, in_reply_to: str | None, references: str | None):
    for candidate in (in_reply_to, references):
        if not candidate:
            continue
        for token in candidate.split():
            row = conn.execute(
                "SELECT * FROM sends WHERE message_id = ?", (token,)
            ).fetchone()
            if row:
                return row
    return None

def process_incoming(conn, *, account_email, from_addr, subject, snippet, body_html,
                      received_at, in_reply_to, references, attachments_base_dir,
                      attachments=()) -> dict:
    kind = classify_kind(from_addr, subject)
    matched_send = find_matching_send(conn, in_reply_to, references)
    thread_id = matched_send["thread_id"] if matched_send else None
    matched_message_id = matched_send["message_id"] if matched_send else None
    effective_kind = kind if thread_id else "other"
    inbox_id = inbox_repo.create(
        conn, account_email=account_email, kind=effective_kind, from_addr=from_addr,
        subject=subject, snippet=snippet, body_html=body_html, received_at=received_at,
        thread_id=thread_id, matched_message_id=matched_message_id,
    )
    for filename, content, content_type in attachments:
        rel_path = files.save(attachments_base_dir, "inbox_message", inbox_id, filename, content)
        attachments_repo.create(
            conn, owner_type="inbox_message", owner_id=inbox_id, filename=filename,
            content_type=content_type, size_bytes=len(content), stored_path=rel_path,
        )
    if thread_id:
        new_status = "bounced" if kind == "bounce" else "replied"
        threads_repo.set_status(conn, thread_id, new_status, changed_by="system",
                                 reason=f"IMAP {kind} detected", lock=True)
        sends_repo.cancel_scheduled_for_thread(conn, thread_id)
    return {"id": inbox_id, "thread_id": thread_id, "kind": effective_kind}
```

- [ ] **Step 4: Write `app/services/domain_stats.py`**

```python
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
```

- [ ] **Step 5: Write `app/services/export.py`**

```python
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
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_matching.py tests/test_domain_stats.py tests/test_export.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/services/matching.py app/services/domain_stats.py app/services/export.py tests/test_matching.py tests/test_domain_stats.py tests/test_export.py
git commit -m "Add reply/bounce matching, domain stats, and export services"
```

---

## Task 8: SMTP sender (MIME construction + send)

**Files:**
- Create: `app/email_sender/smtp_client.py`
- Test: `tests/test_smtp_client.py`

**Interfaces:**
- Consumes: `attachments_repo.list_for`, `app.storage.files.read`.
- Produces: `smtp_client.build_message(*, from_addr, to_email, cc_email, bcc_email, subject, body_html, body_text, message_id, in_reply_to=None, attachments: list[tuple[str, bytes, str]] = ()) -> email.message.EmailMessage` — `attachments` is `(filename, content, content_type)` tuples; sets `Message-ID`, and when `in_reply_to` is given, sets both `In-Reply-To` and `References` headers to it.
- Produces: `smtp_client.send(conn_settings: dict, message: "EmailMessage") -> None` — `conn_settings` is `{"smtp_host", "smtp_port", "email", "app_password"}`; opens `smtplib.SMTP`, `starttls()`, `login()`, `send_message()`.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_smtp_client.py
from unittest.mock import MagicMock, patch
from app.email_sender import smtp_client

def test_build_message_sets_headers_and_body():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Hello", body_html="<p>Hi</p>", body_text="Hi",
        message_id="<test@mail>",
    )
    assert msg["Subject"] == "Hello"
    assert msg["From"] == "a@gmail.com"
    assert msg["To"] == "x@y.com"
    assert msg["Message-ID"] == "<test@mail>"
    assert msg.get_body(preferencelist=("html",)).get_content().strip() == "<p>Hi</p>"

def test_build_message_sets_in_reply_to():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Re: Hello", body_html="<p>Hi</p>", body_text="Hi",
        message_id="<test2@mail>", in_reply_to="<test@mail>",
    )
    assert msg["In-Reply-To"] == "<test@mail>"
    assert msg["References"] == "<test@mail>"

def test_build_message_includes_attachment():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Hi", body_html="<p>Hi</p>", body_text="Hi", message_id="<t@mail>",
        attachments=[("resume.pdf", b"%PDF-1.4 fake", "application/pdf")],
    )
    filenames = [part.get_filename() for part in msg.iter_attachments()]
    assert "resume.pdf" in filenames

def test_send_calls_smtp_login_and_send_message():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Hi", body_html="<p>Hi</p>", body_text="Hi", message_id="<t@mail>",
    )
    with patch("app.email_sender.smtp_client.smtplib.SMTP") as mock_smtp_cls:
        mock_smtp = MagicMock()
        mock_smtp_cls.return_value.__enter__.return_value = mock_smtp
        smtp_client.send(
            {"smtp_host": "smtp.gmail.com", "smtp_port": 587,
             "email": "a@gmail.com", "app_password": "secret"},
            msg,
        )
        mock_smtp.starttls.assert_called_once()
        mock_smtp.login.assert_called_once_with("a@gmail.com", "secret")
        mock_smtp.send_message.assert_called_once_with(msg)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_smtp_client.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/email_sender/smtp_client.py`**

```python
import smtplib
from email.message import EmailMessage

def build_message(*, from_addr, to_email, cc_email, bcc_email, subject,
                   body_html, body_text, message_id, in_reply_to=None,
                   attachments=()) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to_email
    if cc_email:
        msg["Cc"] = cc_email
    if bcc_email:
        msg["Bcc"] = bcc_email
    msg["Subject"] = subject
    msg["Message-ID"] = message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to

    msg.set_content(body_text or "")
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    for filename, content, content_type in attachments:
        maintype, _, subtype = (content_type or "application/octet-stream").partition("/")
        msg.add_attachment(content, maintype=maintype or "application", subtype=subtype or "octet-stream", filename=filename)

    return msg

def send(conn_settings: dict, message: EmailMessage) -> None:
    with smtplib.SMTP(conn_settings["smtp_host"], conn_settings["smtp_port"]) as smtp:
        smtp.starttls()
        smtp.login(conn_settings["email"], conn_settings["app_password"])
        smtp.send_message(message)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_smtp_client.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/email_sender/smtp_client.py tests/test_smtp_client.py
git commit -m "Add SMTP MIME construction and sending"
```

---

## Task 9: IMAP poller

**Files:**
- Create: `app/email_sender/imap_client.py`
- Test: `tests/test_imap_client.py`

**Interfaces:**
- Produces: `imap_client.fetch_new_messages(conn_settings: dict, last_uid: int) -> list[dict]` — `conn_settings` is `{"imap_host", "imap_port", "email", "app_password"}`; connects via `imaplib.IMAP4_SSL`, selects INBOX, `UID SEARCH UID {last_uid+1}:*`, fetches each, parses with `email.message_from_bytes`, returns a list of `{"uid", "from_addr", "subject", "snippet", "body_html", "received_at", "in_reply_to", "references", "attachments"}` ordered by UID ascending, where `attachments` is a list of `(filename, content_bytes, content_type)` tuples for any MIME part with a filename (`Content-Disposition: attachment` or any part where `get_filename()` is set). Returns `[]` if `last_uid+1:*` yields no new UIDs (guards against IMAP returning the last message again when the range is empty).

- [ ] **Step 1: Write failing test (mocking imaplib)**

```python
# tests/test_imap_client.py
from unittest.mock import MagicMock, patch
from app.email_sender import imap_client

RAW_EMAIL = (
    b"From: sender@x.com\r\n"
    b"Subject: Re: Hello\r\n"
    b"Message-ID: <reply@x.com>\r\n"
    b"In-Reply-To: <original@mail>\r\n"
    b"References: <original@mail>\r\n"
    b"Date: Mon, 1 Jan 2026 09:00:00 +0000\r\n"
    b"Content-Type: text/plain\r\n\r\n"
    b"Thanks for reaching out!"
)

def test_fetch_new_messages_parses_headers_and_body():
    with patch("app.email_sender.imap_client.imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.search.return_value = ("OK", [b"5"])
        mock_imap.fetch.return_value = ("OK", [(b"5 (RFC822 {123}", RAW_EMAIL)])

        results = imap_client.fetch_new_messages(
            {"imap_host": "imap.gmail.com", "imap_port": 993,
             "email": "a@gmail.com", "app_password": "secret"},
            last_uid=4,
        )

        assert len(results) == 1
        msg = results[0]
        assert msg["uid"] == 5
        assert msg["from_addr"] == "sender@x.com"
        assert msg["subject"] == "Re: Hello"
        assert msg["in_reply_to"] == "<original@mail>"
        assert "Thanks for reaching out" in msg["snippet"]
        assert msg["attachments"] == []
        mock_imap.login.assert_called_once_with("a@gmail.com", "secret")

RAW_EMAIL_WITH_ATTACHMENT = (
    b"From: sender@x.com\r\n"
    b"Subject: My resume\r\n"
    b"Message-ID: <withatt@x.com>\r\n"
    b"Date: Mon, 1 Jan 2026 09:00:00 +0000\r\n"
    b'Content-Type: multipart/mixed; boundary="BOUNDARY"\r\n\r\n'
    b"--BOUNDARY\r\n"
    b"Content-Type: text/plain\r\n\r\n"
    b"Please see attached.\r\n"
    b"--BOUNDARY\r\n"
    b'Content-Type: application/pdf; name="resume.pdf"\r\n'
    b'Content-Disposition: attachment; filename="resume.pdf"\r\n'
    b"Content-Transfer-Encoding: base64\r\n\r\n"
    b"JVBERi0xLjQgZmFrZQ==\r\n"
    b"--BOUNDARY--\r\n"
)

def test_fetch_new_messages_extracts_attachments():
    with patch("app.email_sender.imap_client.imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.search.return_value = ("OK", [b"7"])
        mock_imap.fetch.return_value = ("OK", [(b"7 (RFC822 {321}", RAW_EMAIL_WITH_ATTACHMENT)])

        results = imap_client.fetch_new_messages(
            {"imap_host": "imap.gmail.com", "imap_port": 993,
             "email": "a@gmail.com", "app_password": "secret"},
            last_uid=6,
        )

        assert len(results) == 1
        attachments = results[0]["attachments"]
        assert len(attachments) == 1
        filename, content, content_type = attachments[0]
        assert filename == "resume.pdf"
        assert content_type == "application/pdf"
        assert content.startswith(b"%PDF")

def test_fetch_new_messages_returns_empty_when_no_new_uids():
    with patch("app.email_sender.imap_client.imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.search.return_value = ("OK", [b""])
        results = imap_client.fetch_new_messages(
            {"imap_host": "imap.gmail.com", "imap_port": 993,
             "email": "a@gmail.com", "app_password": "secret"},
            last_uid=10,
        )
        assert results == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_imap_client.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/email_sender/imap_client.py`**

```python
import imaplib
import email
from email.utils import parsedate_to_datetime

def _extract_body_and_attachments(msg) -> tuple[str | None, str, list[tuple[str, bytes, str]]]:
    body_html = None
    body_text = ""
    attachments = []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        filename = part.get_filename()
        if filename:
            attachments.append((filename, part.get_content(), part.get_content_type()))
            continue
        ctype = part.get_content_type()
        if ctype == "text/html" and body_html is None:
            body_html = part.get_content()
        elif ctype == "text/plain" and not body_text:
            body_text = part.get_content()
    return body_html, body_text, attachments

def fetch_new_messages(conn_settings: dict, last_uid: int) -> list[dict]:
    imap = imaplib.IMAP4_SSL(conn_settings["imap_host"], conn_settings["imap_port"])
    try:
        imap.login(conn_settings["email"], conn_settings["app_password"])
        imap.select("INBOX")
        status, uid_data = imap.search(None, f"UID {last_uid + 1}:*")
        uids = [int(u) for u in uid_data[0].split() if u] if uid_data and uid_data[0] else []
        uids = [u for u in uids if u > last_uid]

        results = []
        for uid in uids:
            status, msg_data = imap.fetch(str(uid), "(RFC822)")
            raw = msg_data[0][1]
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            body_html, body_text, attachments = _extract_body_and_attachments(msg)
            snippet = (body_text or "")[:200]
            date_header = msg.get("Date")
            received_at = parsedate_to_datetime(date_header).isoformat() if date_header else None
            results.append({
                "uid": uid,
                "from_addr": email.utils.parseaddr(msg.get("From", ""))[1],
                "subject": msg.get("Subject", ""),
                "snippet": snippet,
                "body_html": body_html,
                "received_at": received_at,
                "in_reply_to": msg.get("In-Reply-To"),
                "references": msg.get("References"),
                "attachments": attachments,
            })
        return results
    finally:
        try:
            imap.logout()
        except Exception:
            pass
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_imap_client.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/email_sender/imap_client.py tests/test_imap_client.py
git commit -m "Add IMAP polling client"
```

---

## Task 10: Background jobs (scheduler tick + IMAP poll)

**Files:**
- Create: `app/jobs/scheduler_job.py`
- Create: `app/jobs/imap_poll_job.py`
- Test: `tests/test_scheduler_job.py`
- Test: `tests/test_imap_poll_job.py`

**Interfaces:**
- Consumes: `sends_repo.due_now`, `attachments_repo.list_for`, `files.read`, `smtp_client.build_message/send`, `accounts_repo.get`.
- Produces: `scheduler_job.run_once(conn, attachments_base_dir: str, now: datetime | None = None) -> int` — sends every due `sends` row, then calls `cadence.apply_post_cadence_behavior(conn, now)` so cadence-completion checks run on the same tick as sending. Returns count sent (not counting completions). On `smtp_client.send` raising, calls `sends_repo.mark_failed` for that row and continues to the next.
- Consumes: `imap_client.fetch_new_messages`, `matching.process_incoming`, `accounts_repo.list_active/update_last_seen_uid`.
- Produces: `imap_poll_job.run_once(conn, attachments_base_dir: str, fetch_fn=imap_client.fetch_new_messages) -> int` — polls every active account, feeds each message (including its `attachments` list) through `matching.process_incoming(..., attachments_base_dir=attachments_base_dir, attachments=msg["attachments"])`, updates `last_seen_uid` to the max UID seen, returns total messages processed. `fetch_fn` is injectable for testing.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_scheduler_job.py
from datetime import datetime, timedelta
from unittest.mock import patch
from app.db import accounts_repo, sends_repo
from app.jobs import scheduler_job
from tests.test_accounts_repo import make_account

def test_run_once_sends_due_and_marks_sent(db, tmp_path):
    accounts_repo.create(db, **make_account())
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Hi", body_text="hi",
                             scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                             status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send") as mock_send:
        count = scheduler_job.run_once(db, str(tmp_path))
        assert count == 1
        mock_send.assert_called_once()
    row = sends_repo.get(db, sid)
    assert row["status"] == "sent"
    assert row["message_id"]

def test_run_once_marks_failed_on_smtp_error(db, tmp_path):
    accounts_repo.create(db, **make_account())
    sid = sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Hi", body_text="hi",
                             scheduled_for=(datetime.now() - timedelta(minutes=1)).isoformat(),
                             status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send", side_effect=Exception("smtp down")):
        scheduler_job.run_once(db, str(tmp_path))
    assert sends_repo.get(db, sid)["status"] == "failed"

def test_run_once_ignores_not_yet_due(db, tmp_path):
    accounts_repo.create(db, **make_account())
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="Hi",
                       scheduled_for=(datetime.now() + timedelta(hours=1)).isoformat(),
                       status="scheduled")
    with patch("app.jobs.scheduler_job.smtp_client.send") as mock_send:
        count = scheduler_job.run_once(db, str(tmp_path))
        assert count == 0
        mock_send.assert_not_called()

def test_run_once_also_applies_post_cadence_behavior(db, tmp_path):
    from app.db import threads_repo
    accounts_repo.create(db, **make_account())
    created = datetime.now() - timedelta(days=10)
    tid = threads_repo.create(db, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], post_cadence_behavior="complete")
    db.execute("UPDATE threads SET created_at = ? WHERE id = ?", (created.isoformat(), tid))
    sends_repo.create(db, to_email="x@y.com", from_account="a@gmail.com", subject="F/U",
                       thread_id=tid, status="sent",
                       sent_at=(created + timedelta(days=5)).isoformat())
    db.commit()
    scheduler_job.run_once(db, str(tmp_path))
    assert threads_repo.get(db, tid)["status"] == "completed"
```

```python
# tests/test_imap_poll_job.py
from app.db import accounts_repo, attachments_repo
from app.jobs import imap_poll_job
from tests.test_accounts_repo import make_account

def test_run_once_processes_messages_and_advances_uid(db, tmp_path):
    accounts_repo.create(db, **make_account())

    def fake_fetch(conn_settings, last_uid):
        return [
            {"uid": 5, "from_addr": "x@y.com", "subject": "Re: Hi", "snippet": "thanks",
             "body_html": None, "received_at": "2026-01-01T09:00:00",
             "in_reply_to": None, "references": None, "attachments": []},
        ]

    count = imap_poll_job.run_once(db, str(tmp_path), fetch_fn=fake_fetch)
    assert count == 1
    assert accounts_repo.get(db, "a@gmail.com")["last_seen_uid"] == 5

def test_run_once_stores_message_attachments(db, tmp_path):
    accounts_repo.create(db, **make_account())

    def fake_fetch(conn_settings, last_uid):
        return [
            {"uid": 9, "from_addr": "x@y.com", "subject": "My resume", "snippet": "see attached",
             "body_html": None, "received_at": "2026-01-01T09:00:00",
             "in_reply_to": None, "references": None,
             "attachments": [("resume.pdf", b"%PDF-1.4 fake", "application/pdf")]},
        ]

    imap_poll_job.run_once(db, str(tmp_path), fetch_fn=fake_fetch)
    inbox_row = db.execute("SELECT id FROM inbox_messages WHERE subject='My resume'").fetchone()
    stored = attachments_repo.list_for(db, "inbox_message", inbox_row["id"])
    assert len(stored) == 1
    assert stored[0]["filename"] == "resume.pdf"

def test_run_once_skips_inactive_accounts(db, tmp_path):
    accounts_repo.create(db, **make_account())
    accounts_repo.set_active(db, "a@gmail.com", False)

    def fake_fetch(conn_settings, last_uid):
        raise AssertionError("should not be called for inactive accounts")

    count = imap_poll_job.run_once(db, str(tmp_path), fetch_fn=fake_fetch)
    assert count == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_scheduler_job.py tests/test_imap_poll_job.py -v`
Expected: FAIL (`ModuleNotFoundError`)

- [ ] **Step 3: Write `app/jobs/scheduler_job.py`**

```python
from datetime import datetime
from email.utils import make_msgid
from app.db import sends_repo, accounts_repo, attachments_repo
from app.email_sender import smtp_client
from app.storage import files
from app.services import cadence

def run_once(conn, attachments_base_dir: str, now: datetime | None = None) -> int:
    now = now or datetime.now()
    sent_count = 0
    for send_row in sends_repo.due_now(conn, now.isoformat()):
        account = accounts_repo.get(conn, send_row["from_account"])
        message_id = make_msgid()
        attachment_tuples = []
        for att in attachments_repo.list_for(conn, "send", send_row["id"]):
            content = files.read(attachments_base_dir, att["stored_path"])
            attachment_tuples.append((att["filename"], content, att["content_type"]))

        message = smtp_client.build_message(
            from_addr=account["email"], to_email=send_row["to_email"],
            cc_email=send_row["cc_email"], bcc_email=send_row["bcc_email"],
            subject=send_row["subject"], body_html=send_row["body_html"],
            body_text=send_row["body_text"], message_id=message_id,
            in_reply_to=send_row["in_reply_to"], attachments=attachment_tuples,
        )
        try:
            smtp_client.send(
                {"smtp_host": account["smtp_host"], "smtp_port": account["smtp_port"],
                 "email": account["email"], "app_password": account["app_password"]},
                message,
            )
            sends_repo.mark_sent(conn, send_row["id"], message_id, datetime.now().isoformat())
            sent_count += 1
        except Exception:
            sends_repo.mark_failed(conn, send_row["id"])
    cadence.apply_post_cadence_behavior(conn, now)
    return sent_count
```

- [ ] **Step 4: Write `app/jobs/imap_poll_job.py`**

```python
from app.db import accounts_repo
from app.services import matching
from app.email_sender import imap_client as _imap_client

def run_once(conn, attachments_base_dir: str, fetch_fn=_imap_client.fetch_new_messages) -> int:
    total = 0
    for account in accounts_repo.list_active(conn):
        conn_settings = {
            "imap_host": account["imap_host"], "imap_port": account["imap_port"],
            "email": account["email"], "app_password": account["app_password"],
        }
        messages = fetch_fn(conn_settings, account["last_seen_uid"])
        max_uid = account["last_seen_uid"]
        for msg in messages:
            matching.process_incoming(
                conn, account_email=account["email"], from_addr=msg["from_addr"],
                subject=msg["subject"], snippet=msg["snippet"], body_html=msg["body_html"],
                received_at=msg["received_at"], in_reply_to=msg["in_reply_to"],
                references=msg["references"], attachments_base_dir=attachments_base_dir,
                attachments=msg.get("attachments", ()),
            )
            max_uid = max(max_uid, msg["uid"])
            total += 1
        if max_uid != account["last_seen_uid"]:
            accounts_repo.update_last_seen_uid(conn, account["email"], max_uid)
    return total
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_scheduler_job.py tests/test_imap_poll_job.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add app/jobs/scheduler_job.py app/jobs/imap_poll_job.py tests/test_scheduler_job.py tests/test_imap_poll_job.py
git commit -m "Add scheduler-tick and IMAP-poll background jobs"
```

---

## Task 11: FastAPI app scaffold, lifespan wiring, base layout

**Files:**
- Create: `app/main.py`
- Create: `app/web/__init__.py`
- Create: `app/web/deps.py`
- Create: `app/web/templates/base.html`
- Create: `app/web/static/style.css`
- Create: `app/web/static/vendor/quill/README.txt`
- Test: `tests/test_main_app.py`

**Interfaces:**
- Produces: `app.web.deps.get_db()` — FastAPI dependency yielding a request-scoped `sqlite3.Connection` opened via `get_connection(settings.db_path)` and closed after the request.
- Produces: `app.main.app` — the FastAPI instance, with a lifespan that starts an `AsyncIOScheduler` running `scheduler_job.run_once` and `imap_poll_job.run_once` on intervals read from `settings_repo` (falling back to the seeded defaults), and mounts `/static`.
- Produces: `base.html` Jinja2 block layout (`{% block content %}`) with top nav linking Dashboard / Compose / Threads / Inbox / Accounts / Settings, and a `<link>` to `/static/style.css`.

- [ ] **Step 1: Write failing test**

```python
# tests/test_main_app.py
from fastapi.testclient import TestClient

def test_app_boots_and_dashboard_route_exists(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    from app.main import app
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_main_app.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'app.main'`)

- [ ] **Step 3: Write `app/web/deps.py`**

```python
from app.config import get_settings
from app.db.connection import get_connection

def get_db():
    settings = get_settings()
    conn = get_connection(settings.db_path)
    try:
        yield conn
    finally:
        conn.close()
```

- [ ] **Step 4: Write `app/web/templates/base.html`**

```html
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{% block title %}Outreach Sender{% endblock %}</title>
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <nav>
    <a href="/">Dashboard</a>
    <a href="/compose">Compose</a>
    <a href="/threads">Threads</a>
    <a href="/inbox">Inbox</a>
    <a href="/accounts">Accounts</a>
    <a href="/settings">Settings</a>
  </nav>
  <main>
    {% block content %}{% endblock %}
  </main>
</body>
</html>
```

- [ ] **Step 5: Write `app/web/static/style.css`**

```css
body { font-family: sans-serif; margin: 0; padding: 0; }
nav { display: flex; gap: 1rem; padding: 1rem; background: #222; }
nav a { color: white; text-decoration: none; }
main { padding: 1.5rem; max-width: 900px; margin: 0 auto; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; }
.warning { color: #b00; font-weight: bold; }
.cap-blocked { color: white; background: #b00; padding: 0.3rem 0.6rem; }
```

- [ ] **Step 6: Note on Quill vendoring**

```
# app/web/static/vendor/quill/README.txt
Download quill.snow.css and quill.min.js from the Quill.js release (version
1.3.7 or later) into this directory before running the app in Task 15.
Referenced from compose.html as /static/vendor/quill/quill.min.js and
/static/vendor/quill/quill.snow.css. No build step, no CDN — plain static files.
```

- [ ] **Step 7: Write `app/main.py`**

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import get_settings
from app.db.connection import get_connection
from app.db import settings_repo
from app.jobs import scheduler_job, imap_poll_job

templates = Jinja2Templates(directory="app/web/templates")

def _run_scheduler_tick():
    settings = get_settings()
    conn = get_connection(settings.db_path)
    try:
        scheduler_job.run_once(conn, settings.attachments_dir)
    finally:
        conn.close()

def _run_imap_poll():
    settings = get_settings()
    conn = get_connection(settings.db_path)
    try:
        imap_poll_job.run_once(conn, settings.attachments_dir)
    finally:
        conn.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    conn = get_connection(settings.db_path)
    scheduler_minutes = int(settings_repo.get(conn, "scheduler_interval_minutes", "2"))
    imap_minutes = int(settings_repo.get(conn, "imap_poll_interval_minutes", "5"))
    conn.close()

    scheduler = AsyncIOScheduler()
    scheduler.add_job(_run_scheduler_tick, "interval", minutes=scheduler_minutes)
    scheduler.add_job(_run_imap_poll, "interval", minutes=imap_minutes)
    scheduler.start()
    yield
    scheduler.shutdown()

app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/web/static"), name="static")

@app.get("/", response_class=HTMLResponse)
def dashboard_placeholder():
    return "<html><body><h1>Outreach Sender</h1></body></html>"
```

- [ ] **Step 8: Run test to verify it passes**

Run: `pytest tests/test_main_app.py -v`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add app/main.py app/web tests/test_main_app.py
git commit -m "Add FastAPI app scaffold with scheduler/IMAP lifespan wiring"
```

---

## Task 12: Accounts and settings routes + templates

**Files:**
- Create: `app/web/routers/accounts.py`
- Create: `app/web/routers/settings.py`
- Create: `app/web/templates/accounts.html`
- Create: `app/web/templates/settings.html`
- Modify: `app/main.py:38-45` (include the two new routers)
- Test: `tests/test_web_accounts.py`
- Test: `tests/test_web_settings.py`

**Interfaces:**
- Produces routes: `GET /accounts` (list + add form), `POST /accounts` (create), `POST /accounts/{email}/toggle-active`, `POST /accounts/{email}/update` (display_name, daily_cap_override, hard_block_enabled).
- Produces routes: `GET /settings`, `POST /settings` (updates `default_daily_cap`, `scheduler_interval_minutes`, `imap_poll_interval_minutes` via `settings_repo.set`).

- [ ] **Step 1: Write failing tests**

```python
# tests/test_web_accounts.py
from fastapi.testclient import TestClient

def test_create_account_via_form(client):
    response = client.post("/accounts", data={
        "email": "a@gmail.com", "app_password": "x", "display_name": "A",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    listing = client.get("/accounts")
    assert "a@gmail.com" in listing.text

def test_toggle_active(client):
    client.post("/accounts", data={
        "email": "a@gmail.com", "app_password": "x", "display_name": "A",
        "domain": "gmail.com", "smtp_host": "smtp.gmail.com", "smtp_port": "587",
        "imap_host": "imap.gmail.com", "imap_port": "993",
    })
    response = client.post("/accounts/a@gmail.com/toggle-active", follow_redirects=False)
    assert response.status_code in (302, 303)
```

```python
# tests/test_web_settings.py
def test_update_settings(client):
    response = client.post("/settings", data={
        "default_daily_cap": "30", "scheduler_interval_minutes": "3",
        "imap_poll_interval_minutes": "10",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    page = client.get("/settings")
    assert "30" in page.text
```

Add a shared `client` fixture:

```python
# tests/conftest.py (append)
from fastapi.testclient import TestClient

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "attachments"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    import importlib
    import app.main as main_module
    importlib.reload(main_module)
    return TestClient(main_module.app)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_web_accounts.py tests/test_web_settings.py -v`
Expected: FAIL (404 on `/accounts`, `/settings`)

- [ ] **Step 3: Write `app/web/routers/accounts.py`**

```python
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import accounts_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/accounts")
def list_accounts(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("accounts.html", {
        "request": request, "accounts": accounts_repo.list_all(db),
    })

@router.post("/accounts")
def create_account(
    email: str = Form(...), app_password: str = Form(...),
    display_name: str = Form(""), domain: str = Form(...),
    smtp_host: str = Form(...), smtp_port: int = Form(...),
    imap_host: str = Form(...), imap_port: int = Form(...),
    db=Depends(get_db),
):
    accounts_repo.create(
        db, email=email, app_password=app_password, display_name=display_name,
        domain=domain, smtp_host=smtp_host, smtp_port=smtp_port,
        imap_host=imap_host, imap_port=imap_port,
    )
    return RedirectResponse("/accounts", status_code=303)

@router.post("/accounts/{email}/toggle-active")
def toggle_active(email: str, db=Depends(get_db)):
    row = accounts_repo.get(db, email)
    accounts_repo.set_active(db, email, not bool(row["active"]))
    return RedirectResponse("/accounts", status_code=303)

@router.post("/accounts/{email}/update")
def update_account(
    email: str, display_name: str = Form(""),
    daily_cap_override: str = Form(""), hard_block_enabled: bool = Form(False),
    db=Depends(get_db),
):
    accounts_repo.update(
        db, email,
        display_name=display_name,
        daily_cap_override=int(daily_cap_override) if daily_cap_override else None,
        hard_block_enabled=int(hard_block_enabled),
    )
    return RedirectResponse("/accounts", status_code=303)
```

- [ ] **Step 4: Write `app/web/routers/settings.py`**

```python
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import settings_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/settings")
def show_settings(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("settings.html", {
        "request": request,
        "default_daily_cap": settings_repo.get(db, "default_daily_cap", "20"),
        "scheduler_interval_minutes": settings_repo.get(db, "scheduler_interval_minutes", "2"),
        "imap_poll_interval_minutes": settings_repo.get(db, "imap_poll_interval_minutes", "5"),
    })

@router.post("/settings")
def update_settings(
    default_daily_cap: str = Form(...), scheduler_interval_minutes: str = Form(...),
    imap_poll_interval_minutes: str = Form(...), db=Depends(get_db),
):
    settings_repo.set(db, "default_daily_cap", default_daily_cap)
    settings_repo.set(db, "scheduler_interval_minutes", scheduler_interval_minutes)
    settings_repo.set(db, "imap_poll_interval_minutes", imap_poll_interval_minutes)
    return RedirectResponse("/settings", status_code=303)
```

- [ ] **Step 5: Write `app/web/templates/accounts.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Accounts</h1>
<table>
  <tr><th>Email</th><th>Domain</th><th>Active</th><th>Cap override</th><th>Hard block</th><th></th></tr>
  {% for a in accounts %}
  <tr>
    <td>{{ a.email }}</td><td>{{ a.domain }}</td><td>{{ "Yes" if a.active else "No" }}</td>
    <td>{{ a.daily_cap_override or "" }}</td><td>{{ "On" if a.hard_block_enabled else "Off" }}</td>
    <td>
      <form method="post" action="/accounts/{{ a.email }}/toggle-active">
        <button type="submit">{{ "Deactivate" if a.active else "Activate" }}</button>
      </form>
    </td>
  </tr>
  {% endfor %}
</table>

<h2>Add account</h2>
<form method="post" action="/accounts">
  <input name="email" placeholder="email" required>
  <input name="app_password" placeholder="App Password" required>
  <input name="display_name" placeholder="Display name">
  <input name="domain" placeholder="domain (e.g. gmail.com)" required>
  <input name="smtp_host" value="smtp.gmail.com" required>
  <input name="smtp_port" value="587" required>
  <input name="imap_host" value="imap.gmail.com" required>
  <input name="imap_port" value="993" required>
  <button type="submit">Add account</button>
</form>
{% endblock %}
```

- [ ] **Step 6: Write `app/web/templates/settings.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Settings</h1>
<form method="post" action="/settings">
  <label>Default daily cap <input name="default_daily_cap" value="{{ default_daily_cap }}"></label><br>
  <label>Scheduler check interval (min) <input name="scheduler_interval_minutes" value="{{ scheduler_interval_minutes }}"></label><br>
  <label>IMAP poll interval (min) <input name="imap_poll_interval_minutes" value="{{ imap_poll_interval_minutes }}"></label><br>
  <button type="submit">Save</button>
</form>
{% endblock %}
```

- [ ] **Step 7: Wire routers into `app/main.py`**

```python
from app.web.routers import accounts as accounts_router
from app.web.routers import settings as settings_router

app.include_router(accounts_router.router)
app.include_router(settings_router.router)
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `pytest tests/test_web_accounts.py tests/test_web_settings.py -v`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add app/web/routers/accounts.py app/web/routers/settings.py app/web/templates/accounts.html app/web/templates/settings.html app/main.py tests/test_web_accounts.py tests/test_web_settings.py
git commit -m "Add accounts and settings pages"
```

---

## Task 13: Compose route — one-off send/schedule

**Files:**
- Create: `app/web/routers/compose.py`
- Create: `app/web/templates/compose.html`
- Modify: `app/main.py` (include compose router)
- Test: `tests/test_web_compose.py`

**Interfaces:**
- Consumes: `caps.check`, `jitter.apply_jitter`, `sends_repo.create`, `accounts_repo.list_active`, `threads_repo.list_by_status`.
- Produces: `GET /compose` (form: to, cc, bcc, from_account dropdown, subject, body_text — plain textarea for now, rich text arrives in Task 15 — thread_id optional dropdown of active threads, send_now/schedule_for radio), `POST /compose` — on submit: if `send_now`, create a `sends` row with `status='scheduled'`, `scheduled_for=now` (so the very next scheduler tick fires it — keeps a single code path for actually sending) and no jitter; if scheduling, apply jitter to the user's chosen time and store the jittered value; blocks (renders form again with an error) if `caps.check(...)["hard_blocked"]` is true for the selected account.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_web_compose.py
from app.db import accounts_repo
from tests.test_accounts_repo import make_account

def test_compose_form_loads(client, db_direct):
    response = client.get("/compose")
    assert response.status_code == 200
    assert "Compose" in response.text

def test_send_now_creates_send_row(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/compose", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "from_account": "a@gmail.com", "subject": "Hi", "body_text": "Hello",
        "mode": "send_now",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = db_direct.execute("SELECT * FROM sends WHERE subject = 'Hi'").fetchone()
    assert row["status"] == "scheduled"  # picked up by the very next scheduler tick

def test_schedule_applies_jitter(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/compose", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "from_account": "a@gmail.com", "subject": "Later", "body_text": "Hello",
        "mode": "schedule", "scheduled_for": "2026-08-01T09:00",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = db_direct.execute("SELECT * FROM sends WHERE subject = 'Later'").fetchone()
    assert row["scheduled_for"] != "2026-08-01T09:00:00"
    assert row["jitter_applied_minutes"] != 0

def test_hard_blocked_account_rejected(client, db_direct):
    from datetime import datetime
    from app.db import sends_repo
    accounts_repo.create(db_direct, **make_account(daily_cap_override=1, hard_block_enabled=True))
    sid = sends_repo.create(db_direct, to_email="z@z.com", from_account="a@gmail.com", subject="X")
    sends_repo.update(db_direct, sid, status="sent", sent_at=datetime.now().isoformat())
    response = client.post("/compose", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "from_account": "a@gmail.com", "subject": "Blocked", "body_text": "Hello",
        "mode": "send_now",
    })
    assert response.status_code == 200
    assert "cap" in response.text.lower()
    assert db_direct.execute("SELECT * FROM sends WHERE subject = 'Blocked'").fetchone() is None
```

Add a `db_direct` fixture that shares the same DB path as the `client` fixture:

```python
# tests/conftest.py (append)
@pytest.fixture
def db_direct(client):
    from app.config import get_settings
    from app.db.connection import get_connection
    conn = get_connection(get_settings().db_path)
    yield conn
    conn.close()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_web_compose.py -v`
Expected: FAIL (404 on `/compose`)

- [ ] **Step 3: Write `app/web/routers/compose.py`**

```python
from datetime import datetime
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import accounts_repo, threads_repo, sends_repo
from app.services import caps, jitter

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/compose")
def compose_form(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("compose.html", {
        "request": request,
        "accounts": accounts_repo.list_active(db),
        "threads": threads_repo.list_by_status(db, "active"),
        "error": None,
    })

@router.post("/compose")
def submit_compose(
    request: Request,
    to_email: str = Form(...), cc_email: str = Form(""), bcc_email: str = Form(""),
    from_account: str = Form(...), subject: str = Form(...), body_text: str = Form(...),
    mode: str = Form(...), scheduled_for: str = Form(""), thread_id: str = Form(""),
    db=Depends(get_db),
):
    cap_result = caps.check(db, from_account)
    if cap_result["hard_blocked"]:
        return templates.TemplateResponse("compose.html", {
            "request": request, "accounts": accounts_repo.list_active(db),
            "threads": threads_repo.list_by_status(db, "active"),
            "error": f"Daily cap ({cap_result['cap']}) reached for {from_account}; hard block is on.",
        })

    if mode == "send_now":
        final_scheduled_for = datetime.now().isoformat()
        jitter_minutes = 0
    else:
        base_time = datetime.fromisoformat(scheduled_for)
        jittered, jitter_minutes = jitter.apply_jitter(base_time)
        final_scheduled_for = jittered.isoformat()

    sends_repo.create(
        db, to_email=to_email, cc_email=cc_email or None, bcc_email=bcc_email or None,
        from_account=from_account, subject=subject, body_text=body_text,
        thread_id=int(thread_id) if thread_id else None,
        scheduled_for=final_scheduled_for, jitter_applied_minutes=jitter_minutes,
        status="scheduled",
    )
    return RedirectResponse("/", status_code=303)
```

- [ ] **Step 4: Write `app/web/templates/compose.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Compose</h1>
{% if error %}<p class="warning">{{ error }}</p>{% endif %}
<form method="post" action="/compose">
  <input name="to_email" placeholder="To" required><br>
  <input name="cc_email" placeholder="CC"><br>
  <input name="bcc_email" placeholder="BCC"><br>
  <select name="from_account" required>
    {% for a in accounts %}<option value="{{ a.email }}">{{ a.email }}</option>{% endfor %}
  </select><br>
  <select name="thread_id">
    <option value="">-- new thread / one-off --</option>
    {% for t in threads %}<option value="{{ t.id }}">{{ t.company or t.to_email }}</option>{% endfor %}
  </select><br>
  <input name="subject" placeholder="Subject" required><br>
  <textarea name="body_text" placeholder="Body" rows="10" required></textarea><br>
  <label><input type="radio" name="mode" value="send_now" checked> Send now</label>
  <label><input type="radio" name="mode" value="schedule"> Schedule for</label>
  <input type="datetime-local" name="scheduled_for"><br>
  <button type="submit">Submit</button>
</form>
{% endblock %}
```

- [ ] **Step 5: Wire router into `app/main.py`**

```python
from app.web.routers import compose as compose_router
app.include_router(compose_router.router)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_web_compose.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/web/routers/compose.py app/web/templates/compose.html app/main.py tests/test_web_compose.py tests/conftest.py
git commit -m "Add one-off compose send/schedule flow"
```

---

## Task 14: Thread creation flow (cadence, write-now vs remind-later)

**Files:**
- Create: `app/web/routers/thread_create.py`
- Create: `app/web/templates/thread_new.html`
- Modify: `app/main.py` (include thread_create router)
- Test: `tests/test_web_thread_create.py`

**Interfaces:**
- Consumes: `threads_repo.create`, `sends_repo.create`, `jitter.apply_jitter`, `caps.check`.
- Produces: `GET /threads/new` (form: company, contact_label, to/cc/bcc, from_account, cadence_days as comma text e.g. "5,11,18", post_cadence_behavior select, follow_up_mode radio [`write_now`/`remind_later`]; when `write_now`, the form's JS reveals one subject/body block per cadence day parsed client-side — server does not require JS, see Step 3 fallback).
- Produces: `POST /threads/new` — parses `cadence_days` into `list[int]`, calls `threads_repo.create(...)`, always creates the base send (day 0, `send_now` or `schedule_for`), and when `follow_up_mode == "write_now"`, additionally creates one `sends` row per cadence day using `followup_subject_{day}` / `followup_body_{day}` form fields, each `scheduled_for = base_time + day days` (jittered), `thread_id` set, `status='scheduled'`. When `remind_later`, only the base send is created.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_web_thread_create.py
from app.db import accounts_repo
from tests.test_accounts_repo import make_account

def test_thread_new_form_loads(client):
    response = client.get("/threads/new")
    assert response.status_code == 200

def test_remind_later_creates_thread_and_base_send_only(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/threads/new", data={
        "company": "Acme", "contact_label": "Jane", "to_email": "jane@acme.com",
        "cc_email": "", "bcc_email": "", "from_account": "a@gmail.com",
        "cadence_days": "5,11,18", "post_cadence_behavior": "complete",
        "follow_up_mode": "remind_later",
        "base_subject": "Intro", "base_body": "Hi Jane", "base_mode": "send_now",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    thread = db_direct.execute("SELECT * FROM threads WHERE company='Acme'").fetchone()
    assert thread is not None
    sends = db_direct.execute("SELECT * FROM sends WHERE thread_id = ?", (thread["id"],)).fetchall()
    assert len(sends) == 1
    assert sends[0]["subject"] == "Intro"

def test_write_now_creates_base_and_all_followups(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/threads/new", data={
        "company": "Acme", "contact_label": "Jane", "to_email": "jane@acme.com",
        "cc_email": "", "bcc_email": "", "from_account": "a@gmail.com",
        "cadence_days": "5,11", "post_cadence_behavior": "complete",
        "follow_up_mode": "write_now",
        "base_subject": "Intro", "base_body": "Hi Jane", "base_mode": "send_now",
        "followup_subject_5": "Following up", "followup_body_5": "Just checking in",
        "followup_subject_11": "One more try", "followup_body_11": "Last note",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    thread = db_direct.execute("SELECT * FROM threads WHERE company='Acme'").fetchone()
    sends = db_direct.execute(
        "SELECT * FROM sends WHERE thread_id = ? ORDER BY id", (thread["id"],)
    ).fetchall()
    assert len(sends) == 3
    assert sends[1]["subject"] == "Following up"
    assert sends[1]["status"] == "scheduled"
    assert sends[2]["subject"] == "One more try"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_web_thread_create.py -v`
Expected: FAIL (404 on `/threads/new`)

- [ ] **Step 3: Write `app/web/routers/thread_create.py`**

```python
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import accounts_repo, threads_repo, sends_repo
from app.services import jitter

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/threads/new")
def new_thread_form(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("thread_new.html", {
        "request": request, "accounts": accounts_repo.list_active(db),
    })

@router.post("/threads/new")
async def create_thread(request: Request, db=Depends(get_db)):
    form = await request.form()
    cadence_days = [int(d.strip()) for d in form["cadence_days"].split(",") if d.strip()]

    thread_id = threads_repo.create(
        db, to_email=form["to_email"], from_account=form["from_account"],
        cadence_days=cadence_days, company=form.get("company") or None,
        contact_label=form.get("contact_label") or None,
        cc_email=form.get("cc_email") or None, bcc_email=form.get("bcc_email") or None,
        post_cadence_behavior=form.get("post_cadence_behavior", "complete"),
    )

    if form.get("base_mode") == "send_now":
        base_time = datetime.now()
        base_jitter = 0
    else:
        base_time, base_jitter = jitter.apply_jitter(datetime.fromisoformat(form["base_scheduled_for"]))

    sends_repo.create(
        db, thread_id=thread_id, to_email=form["to_email"],
        cc_email=form.get("cc_email") or None, bcc_email=form.get("bcc_email") or None,
        from_account=form["from_account"], subject=form["base_subject"],
        body_text=form["base_body"], scheduled_for=base_time.isoformat(),
        jitter_applied_minutes=base_jitter, status="scheduled",
    )

    if form.get("follow_up_mode") == "write_now":
        for day in cadence_days:
            subject = form.get(f"followup_subject_{day}")
            body = form.get(f"followup_body_{day}")
            if not subject or not body:
                continue
            target_time, followup_jitter = jitter.apply_jitter(base_time + timedelta(days=day))
            sends_repo.create(
                db, thread_id=thread_id, to_email=form["to_email"],
                cc_email=form.get("cc_email") or None, bcc_email=form.get("bcc_email") or None,
                from_account=form["from_account"], subject=subject, body_text=body,
                scheduled_for=target_time.isoformat(), jitter_applied_minutes=followup_jitter,
                status="scheduled",
            )

    return RedirectResponse("/threads", status_code=303)
```

- [ ] **Step 4: Write `app/web/templates/thread_new.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>New Thread</h1>
<form method="post" action="/threads/new">
  <input name="company" placeholder="Company"><br>
  <input name="contact_label" placeholder="Contact name"><br>
  <input name="to_email" placeholder="To" required><br>
  <input name="cc_email" placeholder="CC"><br>
  <input name="bcc_email" placeholder="BCC"><br>
  <select name="from_account" required>
    {% for a in accounts %}<option value="{{ a.email }}">{{ a.email }}</option>{% endfor %}
  </select><br>
  <input name="cadence_days" placeholder="Cadence days e.g. 5,11,18" required><br>
  <select name="post_cadence_behavior">
    <option value="complete">Mark completed after last step</option>
    <option value="manual_task">Create manual follow-up task after last step</option>
    <option value="keep_active">Keep active until manually closed</option>
  </select><br>

  <h3>Base email</h3>
  <input name="base_subject" placeholder="Subject" required><br>
  <textarea name="base_body" placeholder="Body" rows="6" required></textarea><br>
  <label><input type="radio" name="base_mode" value="send_now" checked> Send now</label>
  <label><input type="radio" name="base_mode" value="schedule"> Schedule for</label>
  <input type="datetime-local" name="base_scheduled_for"><br>

  <h3>Follow-ups</h3>
  <label><input type="radio" name="follow_up_mode" value="remind_later" checked>
    Remind me when each is due (write body later)</label><br>
  <label><input type="radio" name="follow_up_mode" value="write_now">
    Write and schedule all follow-ups now</label><br>
  <p><em>If writing now, fill in a subject/body pair per cadence day using field
  names <code>followup_subject_{day}</code> / <code>followup_body_{day}</code>
  (e.g. <code>followup_subject_5</code>) — the compose UI polish (dynamically
  generating one block per day typed into "Cadence days") is a template/JS
  detail, not a data-model concern, and can be refined post-MVP.</em></p>
  <input name="followup_subject_5" placeholder="Day 5 subject (if used)">
  <textarea name="followup_body_5" placeholder="Day 5 body (if used)" rows="4"></textarea><br>
  <input name="followup_subject_11" placeholder="Day 11 subject (if used)">
  <textarea name="followup_body_11" placeholder="Day 11 body (if used)" rows="4"></textarea><br>
  <input name="followup_subject_18" placeholder="Day 18 subject (if used)">
  <textarea name="followup_body_18" placeholder="Day 18 body (if used)" rows="4"></textarea><br>

  <button type="submit">Create thread</button>
</form>
{% endblock %}
```

- [ ] **Step 5: Wire router into `app/main.py`**

```python
from app.web.routers import thread_create as thread_create_router
app.include_router(thread_create_router.router)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_web_thread_create.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/web/routers/thread_create.py app/web/templates/thread_new.html app/main.py tests/test_web_thread_create.py
git commit -m "Add thread creation flow with cadence and follow-up pre-scheduling"
```

---

## Task 15: Rich text (Quill.js) + attachments wired into compose

**Files:**
- Modify: `app/web/templates/compose.html`
- Modify: `app/web/templates/thread_new.html`
- Modify: `app/web/routers/compose.py`
- Modify: `app/web/routers/thread_create.py`
- Create: `app/web/static/compose.js`
- Test: `tests/test_web_compose_rich_text.py`

**Interfaces:**
- Consumes: `bleach.clean` for server-side HTML sanitization before storing/sending.
- Produces: compose routes now accept an additional `body_html` form field (Quill's HTML output) alongside `body_text` (a plain-text fallback the client JS derives from Quill's `getText()`); the server sanitizes `body_html` with an allowlist (`p, br, b, i, u, s, strong, em, h1-h3, ul, ol, li, blockquote, a, table, thead, tbody, tr, td, th, span` tags; `href, style` where safe on `a`) via `bleach.clean(..., tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS)` before saving to `sends.body_html`.
- Produces: multipart file upload field `attachments` (multiple) on both compose forms; on submit, each uploaded file is saved via `app.storage.files.save(attachments_base_dir, "send", send_id, filename, content)` and recorded via `attachments_repo.create(...)`.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_web_compose_rich_text.py
from app.db import accounts_repo, attachments_repo
from tests.test_accounts_repo import make_account

def test_compose_sanitizes_html_and_stores_attachment(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    response = client.post(
        "/compose",
        data={
            "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
            "from_account": "a@gmail.com", "subject": "Hi",
            "body_text": "Hello", "body_html": "<p>Hello <script>alert(1)</script><b>world</b></p>",
            "mode": "send_now",
        },
        files={"attachments": ("resume.pdf", b"%PDF-1.4 fake", "application/pdf")},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    row = db_direct.execute("SELECT * FROM sends WHERE subject='Hi'").fetchone()
    assert "<script>" not in row["body_html"]
    assert "<b>world</b>" in row["body_html"]
    atts = attachments_repo.list_for(db_direct, "send", row["id"])
    assert len(atts) == 1
    assert atts[0]["filename"] == "resume.pdf"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_web_compose_rich_text.py -v`
Expected: FAIL (attachment not stored / `body_html` field not yet accepted)

- [ ] **Step 3: Create `app/services/sanitize.py`**

```python
import bleach

ALLOWED_TAGS = [
    "p", "br", "b", "i", "u", "s", "strong", "em", "h1", "h2", "h3",
    "ul", "ol", "li", "blockquote", "a", "table", "thead", "tbody",
    "tr", "td", "th", "span",
]
ALLOWED_ATTRS = {"a": ["href"], "span": ["style"]}

def clean_html(raw_html: str) -> str:
    return bleach.clean(raw_html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, strip=True)
```

- [ ] **Step 4: Modify `app/web/routers/compose.py`** to accept `body_html` and files

```python
# add imports
from typing import List
from fastapi import UploadFile, File
from app.services.sanitize import clean_html
from app.config import get_settings
from app.db import attachments_repo
from app.storage import files as file_storage

# change submit_compose signature to add:
#   body_html: str = Form(""),
#   attachments: List[UploadFile] = File(default=[]),
# after sends_repo.create(...) returns send_id, do:
```

```python
def submit_compose(
    request: Request,
    to_email: str = Form(...), cc_email: str = Form(""), bcc_email: str = Form(""),
    from_account: str = Form(...), subject: str = Form(...), body_text: str = Form(...),
    body_html: str = Form(""), mode: str = Form(...), scheduled_for: str = Form(""),
    thread_id: str = Form(""), attachments: List[UploadFile] = File(default=[]),
    db=Depends(get_db),
):
    cap_result = caps.check(db, from_account)
    if cap_result["hard_blocked"]:
        return templates.TemplateResponse("compose.html", {
            "request": request, "accounts": accounts_repo.list_active(db),
            "threads": threads_repo.list_by_status(db, "active"),
            "error": f"Daily cap ({cap_result['cap']}) reached for {from_account}; hard block is on.",
        })

    if mode == "send_now":
        final_scheduled_for = datetime.now().isoformat()
        jitter_minutes = 0
    else:
        base_time = datetime.fromisoformat(scheduled_for)
        jittered, jitter_minutes = jitter.apply_jitter(base_time)
        final_scheduled_for = jittered.isoformat()

    cleaned_html = clean_html(body_html) if body_html else None
    send_id = sends_repo.create(
        db, to_email=to_email, cc_email=cc_email or None, bcc_email=bcc_email or None,
        from_account=from_account, subject=subject, body_text=body_text,
        body_html=cleaned_html, thread_id=int(thread_id) if thread_id else None,
        scheduled_for=final_scheduled_for, jitter_applied_minutes=jitter_minutes,
        status="scheduled",
    )

    settings = get_settings()
    for upload in attachments:
        if not upload.filename:
            continue
        content = upload.file.read()
        rel_path = file_storage.save(settings.attachments_dir, "send", send_id, upload.filename, content)
        attachments_repo.create(
            db, owner_type="send", owner_id=send_id, filename=upload.filename,
            content_type=upload.content_type, size_bytes=len(content), stored_path=rel_path,
        )

    return RedirectResponse("/", status_code=303)
```

- [ ] **Step 5: Add Quill + file input to `app/web/templates/compose.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Compose</h1>
{% if error %}<p class="warning">{{ error }}</p>{% endif %}
<link rel="stylesheet" href="/static/vendor/quill/quill.snow.css">
<form method="post" action="/compose" enctype="multipart/form-data" id="compose-form">
  <input name="to_email" placeholder="To" required><br>
  <input name="cc_email" placeholder="CC"><br>
  <input name="bcc_email" placeholder="BCC"><br>
  <select name="from_account" required>
    {% for a in accounts %}<option value="{{ a.email }}">{{ a.email }}</option>{% endfor %}
  </select><br>
  <select name="thread_id">
    <option value="">-- new thread / one-off --</option>
    {% for t in threads %}<option value="{{ t.id }}">{{ t.company or t.to_email }}</option>{% endfor %}
  </select><br>
  <input name="subject" placeholder="Subject" required><br>

  <div id="editor" style="height:200px;"></div>
  <textarea name="body_html" id="body_html" hidden></textarea>
  <textarea name="body_text" id="body_text" hidden></textarea>

  <input type="file" name="attachments" multiple><br>
  <label><input type="radio" name="mode" value="send_now" checked> Send now</label>
  <label><input type="radio" name="mode" value="schedule"> Schedule for</label>
  <input type="datetime-local" name="scheduled_for"><br>
  <button type="submit">Submit</button>
</form>
<script src="/static/vendor/quill/quill.min.js"></script>
<script src="/static/compose.js"></script>
{% endblock %}
```

- [ ] **Step 6: Write `app/web/static/compose.js`**

```javascript
const quill = new Quill('#editor', { theme: 'snow' });

document.getElementById('compose-form').addEventListener('submit', () => {
  document.getElementById('body_html').value = quill.root.innerHTML;
  document.getElementById('body_text').value = quill.getText();
});
```

- [ ] **Step 7: Run test to verify it passes**

Run: `pytest tests/test_web_compose_rich_text.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add app/services/sanitize.py app/web/routers/compose.py app/web/templates/compose.html app/web/static/compose.js tests/test_web_compose_rich_text.py
git commit -m "Add rich-text editor and attachment upload to compose"
```

---

## Task 16: Dashboard (due today/this week + domain stats + upcoming sends)

**Files:**
- Modify: `app/main.py` (replace placeholder `/` route)
- Create: `app/web/routers/dashboard.py`
- Create: `app/web/templates/dashboard.html`
- Test: `tests/test_web_dashboard.py`

**Interfaces:**
- Consumes: `cadence.due_today`, `cadence.due_this_week`, `domain_stats.summary`, `sends_repo.list_scheduled`.
- Produces: `GET /` renders due-today list, due-this-week list, domain stats table, and upcoming scheduled sends (with edit/cancel links pointing at Task 17's routes).

- [ ] **Step 1: Write failing test**

```python
# tests/test_web_dashboard.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_web_dashboard.py -v`
Expected: FAIL (dashboard is still the Task 11 placeholder)

- [ ] **Step 3: Write `app/web/routers/dashboard.py`**

```python
from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.services import cadence, domain_stats
from app.db import sends_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/")
def dashboard(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "due_today": cadence.due_today(db),
        "due_this_week": cadence.due_this_week(db),
        "needs_manual_followup": cadence.needs_manual_followup(db),
        "stats": domain_stats.summary(db),
        "scheduled": sends_repo.list_scheduled(db),
    })
```

- [ ] **Step 4: Write `app/web/templates/dashboard.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Dashboard</h1>

<h2>Due Today</h2>
<table>
  <tr><th>Thread</th><th>Contact</th><th>From</th><th>Day</th></tr>
  {% for d in due_today %}
  <tr><td><a href="/threads/{{ d.thread_id }}">{{ d.company or d.to_email }}</a></td>
      <td>{{ d.to_email }}</td><td>{{ d.from_account }}</td><td>{{ d.cadence_day }}</td></tr>
  {% endfor %}
</table>

<h2>Due This Week</h2>
<table>
  <tr><th>Thread</th><th>Contact</th><th>From</th><th>Day</th><th>Due</th></tr>
  {% for d in due_this_week %}
  <tr><td><a href="/threads/{{ d.thread_id }}">{{ d.company or d.to_email }}</a></td>
      <td>{{ d.to_email }}</td><td>{{ d.from_account }}</td><td>{{ d.cadence_day }}</td>
      <td>{{ d.due_date.date() }}</td></tr>
  {% endfor %}
</table>

<h2>Needs Manual Follow-up</h2>
<table>
  <tr><th>Thread</th><th>Contact</th><th>From</th></tr>
  {% for d in needs_manual_followup %}
  <tr><td><a href="/threads/{{ d.thread_id }}">{{ d.company or d.to_email }}</a></td>
      <td>{{ d.to_email }}</td><td>{{ d.from_account }}</td></tr>
  {% endfor %}
</table>

<h2>Domain Stats</h2>
<table>
  <tr><th>Domain</th><th>Today</th><th>Week</th><th>All-time</th></tr>
  {% for row in stats.by_domain %}
  <tr><td>{{ row.domain }}</td><td>{{ row.today }}</td><td>{{ row.week }}</td><td>{{ row.all_time }}</td></tr>
  {% endfor %}
</table>

<h2>Upcoming Scheduled Sends</h2>
<table>
  <tr><th>When</th><th>From</th><th>To</th><th>Subject</th><th></th></tr>
  {% for s in scheduled %}
  <tr><td>{{ s.scheduled_for }}</td><td>{{ s.from_account }}</td><td>{{ s.to_email }}</td>
      <td>{{ s.subject }}</td><td><a href="/sends/{{ s.id }}/edit">Edit</a></td></tr>
  {% endfor %}
</table>
{% endblock %}
```

- [ ] **Step 5: Remove the placeholder route and wire the router in `app/main.py`**

Replace the `dashboard_placeholder` function and its `@app.get("/")` decorator with:

```python
from app.web.routers import dashboard as dashboard_router
app.include_router(dashboard_router.router)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_web_dashboard.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/web/routers/dashboard.py app/web/templates/dashboard.html app/main.py tests/test_web_dashboard.py
git commit -m "Add dashboard with due follow-ups, domain stats, and upcoming sends"
```

---

## Task 17: Edit/cancel scheduled sends

**Files:**
- Create: `app/web/routers/sends.py`
- Create: `app/web/templates/send_edit.html`
- Modify: `app/main.py` (include sends router)
- Test: `tests/test_web_sends_edit.py`

**Interfaces:**
- Produces: `GET /sends/{id}/edit` (form pre-filled with subject/body/recipients/scheduled_for, only reachable/editable when `status == 'scheduled'`), `POST /sends/{id}/edit` (updates subject/body_text/to_email/cc_email/bcc_email/scheduled_for on the `sends` row; re-applies jitter if `scheduled_for` changed), `POST /sends/{id}/cancel` (sets `status='skipped'`).

- [ ] **Step 1: Write failing tests**

```python
# tests/test_web_sends_edit.py
from datetime import datetime, timedelta
from app.db import accounts_repo, sends_repo
from tests.test_accounts_repo import make_account

def test_edit_scheduled_send(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", body_text="old body",
                             scheduled_for=(datetime.now() + timedelta(days=1)).isoformat(),
                             status="scheduled")
    response = client.post(f"/sends/{sid}/edit", data={
        "to_email": "x@y.com", "cc_email": "", "bcc_email": "",
        "subject": "New subject", "body_text": "new body",
        "scheduled_for": (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    row = sends_repo.get(db_direct, sid)
    assert row["subject"] == "New subject"

def test_cancel_scheduled_send(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    sid = sends_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                             subject="Old", scheduled_for=datetime.now().isoformat(),
                             status="scheduled")
    response = client.post(f"/sends/{sid}/cancel", follow_redirects=False)
    assert response.status_code in (302, 303)
    assert sends_repo.get(db_direct, sid)["status"] == "skipped"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_web_sends_edit.py -v`
Expected: FAIL (404)

- [ ] **Step 3: Write `app/web/routers/sends.py`**

```python
from datetime import datetime
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import sends_repo
from app.services import jitter

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/sends/{send_id}/edit")
def edit_form(send_id: int, request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("send_edit.html", {
        "request": request, "send": sends_repo.get(db, send_id),
    })

@router.post("/sends/{send_id}/edit")
def submit_edit(
    send_id: int, to_email: str = Form(...), cc_email: str = Form(""),
    bcc_email: str = Form(""), subject: str = Form(...), body_text: str = Form(...),
    scheduled_for: str = Form(...), db=Depends(get_db),
):
    new_time, jitter_minutes = jitter.apply_jitter(datetime.fromisoformat(scheduled_for))
    sends_repo.update(
        db, send_id, to_email=to_email, cc_email=cc_email or None,
        bcc_email=bcc_email or None, subject=subject, body_text=body_text,
        scheduled_for=new_time.isoformat(), jitter_applied_minutes=jitter_minutes,
    )
    return RedirectResponse("/", status_code=303)

@router.post("/sends/{send_id}/cancel")
def cancel_send(send_id: int, db=Depends(get_db)):
    sends_repo.update(db, send_id, status="skipped")
    return RedirectResponse("/", status_code=303)
```

- [ ] **Step 4: Write `app/web/templates/send_edit.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Edit Scheduled Send</h1>
<form method="post" action="/sends/{{ send.id }}/edit">
  <input name="to_email" value="{{ send.to_email }}" required><br>
  <input name="cc_email" value="{{ send.cc_email or '' }}"><br>
  <input name="bcc_email" value="{{ send.bcc_email or '' }}"><br>
  <input name="subject" value="{{ send.subject }}" required><br>
  <textarea name="body_text" rows="8">{{ send.body_text or '' }}</textarea><br>
  <input type="datetime-local" name="scheduled_for" value="{{ send.scheduled_for[:16] }}"><br>
  <button type="submit">Save</button>
</form>
<form method="post" action="/sends/{{ send.id }}/cancel">
  <button type="submit">Cancel this send</button>
</form>
{% endblock %}
```

- [ ] **Step 5: Wire router into `app/main.py`**

```python
from app.web.routers import sends as sends_router
app.include_router(sends_router.router)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_web_sends_edit.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/web/routers/sends.py app/web/templates/send_edit.html app/main.py tests/test_web_sends_edit.py
git commit -m "Add edit/cancel for scheduled sends"
```

---

## Task 18: Thread detail (conversation view + manual override + cadence edit)

**Files:**
- Create: `app/web/routers/threads.py`
- Create: `app/web/templates/threads_list.html`
- Create: `app/web/templates/thread_detail.html`
- Modify: `app/main.py` (include threads router)
- Test: `tests/test_web_threads.py`

**Interfaces:**
- Consumes: `sends_repo.list_by_thread`, `inbox_repo.list_by_thread`, `threads_repo.set_status`, `threads_repo.update_cadence`, `threads_repo.status_history`.
- Produces: `GET /threads` (list all threads with status), `GET /threads/{id}` (merges `sends` + `inbox_messages` for the thread into one chronological list using `sent_at or scheduled_for` / `received_at`; shows status history; a manual-status form (`POST /threads/{id}/status`) and a cadence-edit form (`POST /threads/{id}/cadence`)).

- [ ] **Step 1: Write failing tests**

```python
# tests/test_web_threads.py
from datetime import datetime
from app.db import accounts_repo, threads_repo, sends_repo, inbox_repo
from tests.test_accounts_repo import make_account

def test_threads_list(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                         cadence_days=[5], company="Acme")
    response = client.get("/threads")
    assert response.status_code == 200
    assert "Acme" in response.text

def test_thread_detail_shows_conversation(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5], company="Acme")
    sends_repo.create(db_direct, thread_id=tid, to_email="x@y.com", from_account="a@gmail.com",
                       subject="Intro", status="sent", sent_at=datetime.now().isoformat())
    inbox_repo.create(db_direct, account_email="a@gmail.com", thread_id=tid, kind="reply",
                       from_addr="x@y.com", subject="Re: Intro", snippet="thanks",
                       received_at=datetime.now().isoformat())
    response = client.get(f"/threads/{tid}")
    assert "Intro" in response.text
    assert "thanks" in response.text

def test_manual_status_override(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    response = client.post(f"/threads/{tid}/status", data={
        "status": "paused", "reason": "waiting on client",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    assert threads_repo.get(db_direct, tid)["status"] == "paused"

def test_cadence_edit(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    tid = threads_repo.create(db_direct, to_email="x@y.com", from_account="a@gmail.com",
                               cadence_days=[5])
    response = client.post(f"/threads/{tid}/cadence", data={
        "cadence_days": "5,11,18",
    }, follow_redirects=False)
    assert response.status_code in (302, 303)
    import json
    assert json.loads(threads_repo.get(db_direct, tid)["cadence_days"]) == [5, 11, 18]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_web_threads.py -v`
Expected: FAIL (404)

- [ ] **Step 3: Write `app/web/routers/threads.py`**

```python
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from app.web.deps import get_db
from app.db import threads_repo, sends_repo, inbox_repo

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/threads")
def list_threads(request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("threads_list.html", {
        "request": request, "threads": threads_repo.list_all(db),
    })

def _timeline(db, thread_id):
    events = []
    for s in sends_repo.list_by_thread(db, thread_id):
        events.append({"type": "send", "at": s["sent_at"] or s["scheduled_for"], "row": s})
    for m in inbox_repo.list_by_thread(db, thread_id):
        events.append({"type": "inbox", "at": m["received_at"], "row": m})
    return sorted(events, key=lambda e: e["at"] or "")

@router.get("/threads/{thread_id}")
def thread_detail(thread_id: int, request: Request, db=Depends(get_db)):
    return templates.TemplateResponse("thread_detail.html", {
        "request": request, "thread": threads_repo.get(db, thread_id),
        "timeline": _timeline(db, thread_id),
        "history": threads_repo.status_history(db, thread_id),
    })

@router.post("/threads/{thread_id}/status")
def update_status(thread_id: int, status: str = Form(...), reason: str = Form(""), db=Depends(get_db)):
    threads_repo.set_status(db, thread_id, status, changed_by="user",
                             reason=reason or "manual override",
                             lock=status in ("replied", "bounced", "completed"))
    return RedirectResponse(f"/threads/{thread_id}", status_code=303)

@router.post("/threads/{thread_id}/cadence")
def update_cadence(thread_id: int, cadence_days: str = Form(...), db=Depends(get_db)):
    new_cadence = [int(d.strip()) for d in cadence_days.split(",") if d.strip()]
    threads_repo.update_cadence(db, thread_id, new_cadence)
    return RedirectResponse(f"/threads/{thread_id}", status_code=303)
```

- [ ] **Step 4: Write `app/web/templates/threads_list.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Threads</h1>
<a href="/threads/new">+ New thread</a>
<table>
  <tr><th>Company</th><th>Contact</th><th>Status</th></tr>
  {% for t in threads %}
  <tr><td><a href="/threads/{{ t.id }}">{{ t.company or t.to_email }}</a></td>
      <td>{{ t.contact_label or t.to_email }}</td><td>{{ t.status }}</td></tr>
  {% endfor %}
</table>
{% endblock %}
```

- [ ] **Step 5: Write `app/web/templates/thread_detail.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>{{ thread.company or thread.to_email }}</h1>
<p>Status: {{ thread.status }} {% if thread.status_locked %}(locked){% endif %}</p>

<h2>Conversation</h2>
<ul>
  {% for e in timeline %}
    {% if e.type == "send" %}
      <li>[{{ e.at }}] SENT ({{ e.row.status }}): {{ e.row.subject }}</li>
    {% else %}
      <li>[{{ e.at }}] {{ e.row.kind|upper }} from {{ e.row.from_addr }}: {{ e.row.subject }} - {{ e.row.snippet }}</li>
    {% endif %}
  {% endfor %}
</ul>

<h2>Manual status override</h2>
<form method="post" action="/threads/{{ thread.id }}/status">
  <select name="status">
    <option value="active">Active</option>
    <option value="paused">Paused</option>
    <option value="replied">Replied</option>
    <option value="bounced">Bounced</option>
    <option value="completed">Completed</option>
  </select>
  <input name="reason" placeholder="Reason">
  <button type="submit">Set status</button>
</form>

<h2>Edit cadence</h2>
<form method="post" action="/threads/{{ thread.id }}/cadence">
  <input name="cadence_days" value="{{ thread.cadence_days }}">
  <button type="submit">Save cadence</button>
</form>

<h2>Status history</h2>
<ul>
  {% for h in history %}
  <li>[{{ h.changed_at }}] {{ h.old_status }} -> {{ h.new_status }} ({{ h.changed_by }}: {{ h.reason }})</li>
  {% endfor %}
</ul>
{% endblock %}
```

- [ ] **Step 6: Wire router into `app/main.py`**

```python
from app.web.routers import threads as threads_router
app.include_router(threads_router.router)
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `pytest tests/test_web_threads.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add app/web/routers/threads.py app/web/templates/threads_list.html app/web/templates/thread_detail.html app/main.py tests/test_web_threads.py
git commit -m "Add thread list/detail with manual override and cadence editing"
```

---

## Task 19: Unified inbox view with attachment download

**Files:**
- Create: `app/web/routers/inbox.py`
- Create: `app/web/templates/inbox.html`
- Modify: `app/main.py` (include inbox router)
- Test: `tests/test_web_inbox.py`

**Interfaces:**
- Consumes: `inbox_repo.list_all`, `attachments_repo.list_for`, `app.storage.files.resolve_path`.
- Produces: `GET /inbox` lists all `inbox_messages` (from, subject, snippet, account, timestamp, linked thread if any, attachment filenames with download links), newest first. `GET /attachments/{attachment_id}/download` looks up the `attachments` row by id (404 if missing), resolves its `stored_path` under `settings.attachments_dir` via `files.resolve_path`, and returns a `FileResponse` with the original filename — safe against path traversal because `stored_path` always comes from a DB row written by `files.save`, never directly from user input.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_web_inbox.py
from datetime import datetime
from app.db import accounts_repo, inbox_repo, attachments_repo
from app.storage import files
from app.config import get_settings
from tests.test_accounts_repo import make_account

def test_inbox_lists_messages(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    inbox_repo.create(db_direct, account_email="a@gmail.com", kind="reply",
                       from_addr="x@y.com", subject="Re: Hi", snippet="thanks",
                       received_at=datetime.now().isoformat())
    response = client.get("/inbox")
    assert response.status_code == 200
    assert "Re: Hi" in response.text

def test_inbox_shows_attachment_download_link(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    msg_id = inbox_repo.create(db_direct, account_email="a@gmail.com", kind="reply",
                                from_addr="x@y.com", subject="My resume", snippet="see attached",
                                received_at=datetime.now().isoformat())
    settings = get_settings()
    rel_path = files.save(settings.attachments_dir, "inbox_message", msg_id, "resume.pdf", b"%PDF-1.4 fake")
    att_id = attachments_repo.create(db_direct, owner_type="inbox_message", owner_id=msg_id,
                                      filename="resume.pdf", content_type="application/pdf",
                                      size_bytes=13, stored_path=rel_path)
    response = client.get("/inbox")
    assert f"/attachments/{att_id}/download" in response.text

def test_download_attachment_returns_file_bytes(client, db_direct):
    accounts_repo.create(db_direct, **make_account())
    msg_id = inbox_repo.create(db_direct, account_email="a@gmail.com", kind="reply",
                                from_addr="x@y.com", subject="My resume", snippet="see attached",
                                received_at=datetime.now().isoformat())
    settings = get_settings()
    rel_path = files.save(settings.attachments_dir, "inbox_message", msg_id, "resume.pdf", b"%PDF-1.4 fake")
    att_id = attachments_repo.create(db_direct, owner_type="inbox_message", owner_id=msg_id,
                                      filename="resume.pdf", content_type="application/pdf",
                                      size_bytes=13, stored_path=rel_path)
    response = client.get(f"/attachments/{att_id}/download")
    assert response.status_code == 200
    assert response.content == b"%PDF-1.4 fake"

def test_download_attachment_404_when_missing(client):
    response = client.get("/attachments/9999/download")
    assert response.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_web_inbox.py -v`
Expected: FAIL (404 on `/inbox`)

- [ ] **Step 3: Write `app/web/routers/inbox.py`**

```python
import sqlite3
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.templating import Jinja2Templates
from fastapi.responses import FileResponse
from app.web.deps import get_db
from app.db import inbox_repo, attachments_repo
from app.config import get_settings
from app.storage import files

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

@router.get("/inbox")
def unified_inbox(request: Request, db=Depends(get_db)):
    messages = inbox_repo.list_all(db)
    attachments_by_message = {
        m["id"]: attachments_repo.list_for(db, "inbox_message", m["id"]) for m in messages
    }
    return templates.TemplateResponse("inbox.html", {
        "request": request, "messages": messages,
        "attachments_by_message": attachments_by_message,
    })

@router.get("/attachments/{attachment_id}/download")
def download_attachment(attachment_id: int, db=Depends(get_db)):
    row = db.execute("SELECT * FROM attachments WHERE id = ?", (attachment_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Not found")
    settings = get_settings()
    path = files.resolve_path(settings.attachments_dir, row["stored_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(path, filename=row["filename"], media_type=row["content_type"])
```

- [ ] **Step 4: Write `app/web/templates/inbox.html`**

```html
{% extends "base.html" %}
{% block content %}
<h1>Unified Inbox</h1>
<table>
  <tr><th>Received</th><th>Account</th><th>Kind</th><th>From</th><th>Subject</th><th>Snippet</th><th>Attachments</th><th>Thread</th></tr>
  {% for m in messages %}
  <tr>
    <td>{{ m.received_at }}</td><td>{{ m.account_email }}</td><td>{{ m.kind }}</td>
    <td>{{ m.from_addr }}</td><td>{{ m.subject }}</td><td>{{ m.snippet }}</td>
    <td>
      {% for a in attachments_by_message.get(m.id, []) %}
        <a href="/attachments/{{ a.id }}/download">{{ a.filename }}</a>
      {% endfor %}
    </td>
    <td>{% if m.thread_id %}<a href="/threads/{{ m.thread_id }}">View</a>{% endif %}</td>
  </tr>
  {% endfor %}
</table>
{% endblock %}
```

- [ ] **Step 5: Wire router into `app/main.py`**

```python
from app.web.routers import inbox as inbox_router
app.include_router(inbox_router.router)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_web_inbox.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/web/routers/inbox.py app/web/templates/inbox.html app/main.py tests/test_web_inbox.py
git commit -m "Add unified inbox view"
```

---

## Task 20: Export status route

**Files:**
- Create: `app/web/routers/export.py`
- Modify: `app/web/templates/dashboard.html` (add export button)
- Modify: `app/main.py` (include export router)
- Test: `tests/test_web_export.py`

**Interfaces:**
- Consumes: `export.write_export`.
- Produces: `POST /export` writes the file via `export.write_export(db, settings.exports_dir)` and redirects to `/` with the resulting filename shown; `GET /export/{filename}` serves the file for download (`FileResponse`, restricted to files inside `exports_dir` — reject any filename containing `..` or a path separator to prevent path traversal).

- [ ] **Step 1: Write failing test**

```python
# tests/test_web_export.py
from app.db import accounts_repo
from tests.test_accounts_repo import make_account

def test_export_creates_file_and_dashboard_links_it(client, db_direct, tmp_path):
    accounts_repo.create(db_direct, **make_account())
    response = client.post("/export", follow_redirects=False)
    assert response.status_code in (302, 303)
    dashboard = client.get("/")
    assert "schedule_status_" in dashboard.text

def test_export_download_rejects_path_traversal(client):
    response = client.get("/export/..%2F..%2Fetc%2Fpasswd")
    assert response.status_code in (400, 404)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_web_export.py -v`
Expected: FAIL (404 on `/export`)

- [ ] **Step 3: Write `app/web/routers/export.py`**

```python
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse, FileResponse
from pathlib import Path
from app.web.deps import get_db
from app.config import get_settings
from app.services import export as export_service

router = APIRouter()

@router.post("/export")
def create_export(db=Depends(get_db)):
    settings = get_settings()
    export_service.write_export(db, settings.exports_dir)
    return RedirectResponse("/", status_code=303)

@router.get("/export/{filename}")
def download_export(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    settings = get_settings()
    path = Path(settings.exports_dir) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(path)
```

- [ ] **Step 4: Add export button to `app/web/templates/dashboard.html`**

```html
<form method="post" action="/export">
  <button type="submit">Export status</button>
</form>
```

(Insert this immediately below the `<h1>Dashboard</h1>` line.)

- [ ] **Step 5: Wire router into `app/main.py`**

```python
from app.web.routers import export as export_router
app.include_router(export_router.router)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_web_export.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add app/web/routers/export.py app/web/templates/dashboard.html app/main.py tests/test_web_export.py
git commit -m "Add export-status route with path-traversal-safe download"
```

---

## Task 21: Full test suite pass, README, run instructions

**Files:**
- Create: `README.md`
- Modify: none (verification task)

**Interfaces:**
- None new — this task verifies the whole suite together and documents how to run the app.

- [ ] **Step 1: Run the entire test suite**

Run: `pytest -v`
Expected: All tests PASS. If any fail due to cross-test DB state bleed (e.g. two tests both creating `a@gmail.com`), fix by ensuring the `client`/`db_direct` fixtures always point at a fresh `tmp_path` per test (already the case in Task 12's fixture) — check no test reuses another test's `client` fixture instance.

- [ ] **Step 2: Write `README.md`**

```markdown
# Outreach Sender

Local outreach tracking tool: paste an email, send now or schedule it,
track follow-up cadence per thread, and see replies/bounces from all
connected Gmail accounts in one place.

## Setup

    pip install -r requirements.txt

Download Quill.js (1.3.7+) `quill.min.js` and `quill.snow.css` into
`app/web/static/vendor/quill/` (see the README.txt there).

## Run

    uvicorn app.main:app --reload

Then open http://127.0.0.1:8000

## Connect a Gmail account

Use a Gmail App Password (Google Account -> Security -> App Passwords),
not your normal password. Add it on the Accounts page with:
- SMTP: smtp.gmail.com, port 587
- IMAP: imap.gmail.com, port 993

## Tests

    pytest -v
```

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "Add README with setup and run instructions"
```

---

## Task 22: Manual end-to-end smoke test (documented, not automated)

**Files:**
- Create: `docs/superpowers/plans/2026-07-28-manual-smoke-test.md`

**Interfaces:**
- None — this documents the one thing the automated suite cannot cover (spec §11: real Gmail SMTP/IMAP).

- [ ] **Step 1: Write the manual smoke-test checklist**

```markdown
# Manual smoke test (real Gmail accounts required)

Run once after Task 21 passes, using two real Gmail test accounts with App Passwords.

1. Add both accounts on /accounts.
2. Compose a one-off email to a third mailbox you control; Send now. Confirm
   it lands in that mailbox within one scheduler tick (~2 min).
3. Reply from that mailbox. Confirm within one IMAP poll (~5 min) it shows
   up on /inbox, is matched to nothing (no thread), kind=reply.
4. Create a new thread (cadence 1,2 for a fast test) to the third mailbox,
   "write follow-ups now" mode, Send now on the base email.
5. Reply from the third mailbox to the base email. Confirm: thread status
   flips to replied+locked, the two pre-scheduled follow-ups both move to
   'skipped', and they do NOT get sent.
6. Repeat step 4 without replying; confirm both follow-ups actually send at
   their jittered times and thread auto-completes after the last one
   (default post_cadence_behavior).
7. Send to an intentionally invalid address (e.g. `nonexistent12345@gmail.com`)
   to trigger a real bounce. Confirm it's detected as kind=bounce and the
   thread is marked bounced+locked.
8. Click "Export status" and confirm the downloaded .md file's four sections
   reflect the state from steps 2-7.
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/plans/2026-07-28-manual-smoke-test.md
git commit -m "Add manual end-to-end smoke test checklist"
```
