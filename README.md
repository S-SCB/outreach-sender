# Outreach Sender

Local outreach tracking tool: paste an email, send now or schedule it,
track follow-up cadence per thread, and see replies/bounces from all
connected Gmail accounts in one place.

## Setup

    pip install -r requirements.txt
    npm install

`npm install` vendors the Quill.js rich-text editor assets into
`app/web/static/vendor/quill/` (via the `postinstall` script — see the
README.txt there). Requires Node.js/npm; there's no other frontend
build step.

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
