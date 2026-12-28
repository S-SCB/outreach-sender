# Outreach Sender

A local app that tracks cold emails and follow-ups across several Gmail accounts. You write every email. The app sends it on time, shows what is due next, and stops following up as soon as someone replies.

![Dashboard with follow-ups that are due, sending stats and scheduled emails. The data is made up.](docs/images/dashboard.png)

## What it does

- **Follow-up plan per contact:** set the days (for example 3 and 7) and see what is due today and this week.
- **Scheduled sending:** emails go out in the background, shifted by 15 to 30 minutes so they don't all land at the same moment.
- **One inbox:** replies and bounces from every connected account appear in one place.
- **Automatic stop:** a reply or a bounce cancels the follow-ups that were still planned for that contact.
- **Daily limits:** set a cap per account, with an optional hard block.
- **Rich text and attachments**, plus an export to Markdown.

## How it works

One Python process runs the web app and two timers. SQLite is the only place where data is stored, so you can close the app and carry on later.

| Part | Job |
|:--|:--|
| `app/web` | FastAPI pages and Jinja2 templates |
| `app/services` | Follow-up dates, daily caps, reply matching, stats |
| `app/jobs` | Sends scheduled emails (every 2 minutes) and checks for replies (every 5 minutes) |
| `app/email_sender` | SMTP and IMAP clients |
| `app/db` | SQLite queries, one file per table |

The full design is in [docs/superpowers/specs](docs/superpowers/specs/2026-07-28-outreach-sender-design.md).

## Run it

You need Python and Node.js. Node is only used once, to copy the text editor files into the app.

```sh
pip install -r requirements.txt
npm install
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 and add a Gmail account on the Accounts page. Use a Gmail [App Password](https://myaccount.google.com/apppasswords), not your normal password:

- SMTP: `smtp.gmail.com`, port 587
- IMAP: `imap.gmail.com`, port 993

**Keep it on your own computer.** The app has no login, and App Passwords are stored as plain text in the local database (`data/`, which git ignores).

## Tests

```sh
pip install httpx
pytest
```

126 tests cover the follow-up logic, sending, reply matching and every page.
