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
