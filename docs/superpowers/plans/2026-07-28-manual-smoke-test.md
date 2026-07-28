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
