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
