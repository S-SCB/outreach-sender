import imaplib
import email
import email.policy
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
