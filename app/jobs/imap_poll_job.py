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
