# Outreach Sender (MVP) — Design

Status: approved for implementation planning
Date: 2026-07-28

## 1. Purpose

A locally-run tool that removes the manual busywork of cold-outreach follow-up
across multiple Gmail accounts: compose/schedule emails, track threads and
their follow-up cadence, surface a unified inbox (replies/bounces across all
connected accounts), and never suggest following up on something already
replied to or bounced. The user always writes and decides what to send; the
app only tracks schedules and surfaces what's due.

Single user, no auth system, no cloud deployment for the MVP. SQLite is the
single source of truth — the app holds no meaningful state in memory, so
closing and reopening it (or restarting the process) reproduces the exact
same state, like a real email client.

## 2. Architecture

One Python process: FastAPI (routes + Jinja2 templates) with APScheduler
running in-process via the FastAPI lifespan hook, backed by one SQLite file.
Started with `uvicorn app:app --reload` — no Docker, no external services
beyond the user's own Gmail accounts (SMTP + IMAP via App Passwords).

Two background jobs run on timers inside the same process:

- **Scheduler tick** (every 2 min, configurable): finds `sends` rows with
  `status='scheduled'` and `scheduled_for <= now`, sends via smtplib, updates
  status to `sent`/`failed`.
- **IMAP poll** (every 5 min, configurable): connects to each active account,
  fetches messages since `accounts.last_seen_uid`, matches replies/bounces to
  threads, writes `inbox_messages`, updates thread status, cancels pending
  scheduled follow-ups on threads that just got a reply/bounce.

Rich text composition uses a vendored, no-build-step WYSIWYG library
(Quill.js — static JS/CSS files served locally, no CDN dependency, no bundler)
feeding hidden fields with HTML + a derived plain-text fallback. A toggle
switches the compose box between rich/plain modes. This supersedes the
original PRD's "no JS" framing for the compose box specifically; there is
still no SPA framework and no build step anywhere else in the app.

### 2.1 Module layout (for future cloud portability)

The MVP runs entirely on the user's laptop and requires no cloud
infrastructure. To avoid painting into a corner if it's later moved to a
hosted deployment, the codebase is organized in layers so the storage,
scheduling, and worker logic aren't tangled into route handlers:

```
app/
  config.py          # all hosts/ports/paths/intervals from env vars w/ local defaults
  db/                 # raw sqlite3 access, one module per table, parameterized SQL
                      # (kept close to standard SQL — no SQLite-only syntax where avoidable,
                      #  so swapping to Postgres later is a driver change, not a rewrite)
  services/           # business logic: cadence due-date calc, jitter, reply/bounce
                      # matching, domain stats, export — independent of FastAPI/routes
  jobs/               # scheduler tick + IMAP poll, written as plain functions callable
                      # from APScheduler now or a separate worker process later
  storage/            # attachment file storage behind a small interface
                      # (local filesystem now; swappable for S3-like blob storage later —
                      #  DB stores relative keys, never absolute local paths)
  web/                # FastAPI routers + Jinja2 templates
```

This is ordinary separation of concerns, not extra MVP complexity — it costs
nothing now and avoids a rewrite later.

## 3. Data model

```sql
settings (
  key TEXT PRIMARY KEY, value TEXT
  -- default_daily_cap, scheduler_interval_minutes, imap_poll_interval_minutes
)

accounts (
  email TEXT PRIMARY KEY, app_password TEXT, display_name TEXT, domain TEXT,
  smtp_host TEXT, smtp_port INTEGER, imap_host TEXT, imap_port INTEGER,
  warmup_started_on DATE, daily_cap_override INTEGER,  -- NULL = use settings.default_daily_cap
  hard_block_enabled INTEGER DEFAULT 0,                -- per-account toggle
  last_seen_uid INTEGER, active INTEGER DEFAULT 1
)

threads (
  id INTEGER PRIMARY KEY, company TEXT, contact_label TEXT,
  to_email TEXT, cc_email TEXT, bcc_email TEXT,        -- comma-separated, multiple recipients allowed
  from_account TEXT REFERENCES accounts(email),
  cadence_days TEXT,                                    -- JSON array, e.g. [5,11,18]
  post_cadence_behavior TEXT DEFAULT 'complete',        -- complete | manual_task | keep_active
  status TEXT DEFAULT 'active',                         -- active|paused|replied|bounced|completed
  status_locked INTEGER DEFAULT 0,                      -- true once manually set; blocks auto status changes
  created_at TIMESTAMP
)

thread_status_history (
  id INTEGER PRIMARY KEY, thread_id INTEGER REFERENCES threads(id),
  old_status TEXT, new_status TEXT, changed_by TEXT,    -- 'system' | 'user'
  reason TEXT, changed_at TIMESTAMP
)

thread_cadence_history (
  id INTEGER PRIMARY KEY, thread_id INTEGER REFERENCES threads(id),
  old_cadence TEXT, new_cadence TEXT, changed_at TIMESTAMP
)

sends (
  id INTEGER PRIMARY KEY, thread_id INTEGER REFERENCES threads(id),  -- nullable: one-off emails
  to_email TEXT, cc_email TEXT, bcc_email TEXT, from_account TEXT REFERENCES accounts(email),
  subject TEXT, body_html TEXT, body_text TEXT,
  scheduled_for TIMESTAMP, jitter_applied_minutes INTEGER, sent_at TIMESTAMP,
  message_id TEXT, status TEXT DEFAULT 'scheduled',     -- scheduled|sent|skipped|failed
  in_reply_to TEXT
)

inbox_messages (
  id INTEGER PRIMARY KEY, account_email TEXT REFERENCES accounts(email),
  thread_id INTEGER REFERENCES threads(id),             -- nullable if unmatched
  kind TEXT,                                             -- reply|bounce|other
  from_addr TEXT, subject TEXT, snippet TEXT, body_html TEXT,
  received_at TIMESTAMP, matched_message_id TEXT
)

attachments (
  id INTEGER PRIMARY KEY, owner_type TEXT,               -- 'send' | 'inbox_message'
  owner_id INTEGER, filename TEXT, content_type TEXT,
  size_bytes INTEGER, stored_path TEXT, created_at TIMESTAMP
)
```

## 4. Core flows

### 4.1 Compose (the main daily-use screen)

Fields: To (multiple addresses), CC, BCC, From account (dropdown; shows a
warning banner if today's sent count for that account is at/over its
effective cap — `daily_cap_override` or `settings.default_daily_cap`; blocks
the send if `hard_block_enabled` is on for that account and the cap is hit),
Subject, Body (rich text ⟷ plain text toggle with live preview), attachments
(file picker, multiple files, any type — stored via the storage interface,
metadata in `attachments`), and either **Send now** or **Schedule for
[date/time]**.

A "part of a thread" toggle either attaches the send to an existing thread or
starts a new one. Starting a new thread additionally asks for:

- Cadence days (e.g. `5,11,18`)
- Post-cadence behavior: complete (default) | create manual follow-up task |
  keep active
- **Write follow-ups now** vs **remind me later**:
  - *Write now*: the form expands with one compose block per cadence day.
    Each becomes its own `sends` row (`status='scheduled'`,
    `scheduled_for = base_send_time + N days`, jitter applied once at
    creation). These remain visible and fully editable (subject, body,
    recipients, attachments, scheduled time) in "Upcoming Scheduled Sends"
    until they fire.
  - *Remind later*: only the base email is created now. The cadence lives on
    the thread and drives future "Due today/this week" prompts, at which
    point the user pastes in that follow-up the same way (send now or
    schedule).

Jitter (±15–30 min, randomized) is computed once when a send is scheduled and
folded directly into the stored `scheduled_for` — the user always sees and
can edit the real, final time; there's no separate hidden fire-time
adjustment.

### 4.2 Follow-up suggestions

"Due today" / "Due this week" lists cadence steps that don't already have a
`sends` row covering them (i.e., threads in "remind later" mode, or
individual steps the user hasn't pre-written) where
`created_at + cadence_day` falls in range and `threads.status = 'active'`.

### 4.3 Reply/bounce detection

IMAP poll fetches new messages per account since `last_seen_uid`, parses
`In-Reply-To`/`References` against `sends.message_id`, and classifies
mailer-daemon/postmaster senders (or standard bounce subject patterns) as
`kind='bounce'`. On a match:

- Insert `inbox_messages` row (with attachment metadata + downloaded files
  for any attachments on the incoming message).
- Update `threads.status` (`replied`/`bounced`) and set `status_locked = 1`,
  unless already locked by a prior manual action — a locked thread is never
  auto-changed again.
- Log the change to `thread_status_history` (`changed_by='system'`).
- Cancel (`status='skipped'`) any still-`scheduled` `sends` rows on that
  thread — pre-written follow-ups never fire after a reply/bounce.

### 4.4 Manual override

The thread view lets the user manually set status (active/paused/replied/
bounced/completed) and edit the cadence at any time. Every manual change is
logged to `thread_status_history` (`changed_by='user'`) /
`thread_cadence_history`, and manually setting status to
replied/bounced/completed sets `status_locked = 1` (further auto-detection is
blocked until the user changes it again).

### 4.5 Cadence completion

When the last cadence step for a thread has been sent and no reply/bounce has
arrived, `post_cadence_behavior` determines what happens: auto-mark
`completed` (default), create an open-ended manual follow-up task (no fixed
date, just an entry needing attention), or keep the thread `active`
indefinitely.

## 5. Domain stats

Dashboard section aggregating `sends` where `status='sent'`, grouped by
`from_account` and by `accounts.domain`, for: today, this week, all-time.
Shows per-account and per-domain totals so the user can see concentration
across domains at a glance.

## 6. Accounts & settings

A simple accounts page lists connected Gmail accounts (email, display name,
domain, active toggle, daily cap override, hard-block toggle, warmup start
date) with a form to add a new account (email, App Password, SMTP/IMAP host
+ port — pre-filled with Gmail's standard values) or edit/deactivate an
existing one. A separate settings section exposes the global
`default_daily_cap` and the two poll intervals (`scheduler_interval_minutes`,
`imap_poll_interval_minutes`), seeded with sane defaults (cap 20/day,
scheduler tick 2 min, IMAP poll 5 min) and editable at any time.

## 7. Unified inbox

A single view listing `inbox_messages` across all accounts (from, subject,
snippet, account, timestamp, matched thread if any), newest first, with
downloadable attachments.

## 8. Export status

An "Export status" button writes a timestamped Markdown file (e.g.
`exports/schedule_status_2026-07-28.md`) with sections: Upcoming Scheduled
Sends, Due Follow-ups (today/this week), Domain Send Counts, Recent
Replies/Bounces. Intended to be pasted directly into a separate Claude chat.

## 9. Explicitly deferred (post-MVP)

Email templates, HTML signatures, inline images embedded in the body,
drag-and-drop attachment reordering, and formatted Reply/Reply-All/Forward
that preserves the original message. These are real requirements the user
wants, just not blocking the first working version.

## 10. Still out of scope (per original PRD, unchanged)

No job scraping, no AI-assisted drafting/research inside the app, no
auto-sending of a follow-up without the user pasting the body in each time,
no OAuth/multi-user auth/cloud hosting for the MVP, no mobile app or push
notifications, no live connection to Claude/any AI API from inside the app.

## 11. Testing approach

- `pytest` for the `services/` layer against a temp SQLite DB: cadence
  due-date calculation, jitter bounds, reply/bounce matching heuristics,
  domain stat aggregation, cap/hard-block logic, status-lock behavior.
- Manual smoke test against a real Gmail test account for actual SMTP send +
  IMAP poll + reply/bounce detection, since that can't be meaningfully
  mocked end-to-end.

## 12. Open decisions deliberately left to the implementation plan

- Exact Quill.js integration approach (vendored file layout, sanitization of
  pasted HTML before storing/sending).
- Exact bounce-detection subject/sender heuristics (a starting heuristic
  list, refinable later).
