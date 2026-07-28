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
