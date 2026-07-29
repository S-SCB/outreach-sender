from datetime import datetime
from email.utils import make_msgid
from app.db import sends_repo, accounts_repo, attachments_repo
from app.email_sender import smtp_client
from app.storage import files
from app.services import cadence, caps

def run_once(conn, attachments_base_dir: str, now: datetime | None = None) -> int:
    now = now or datetime.now()
    sent_count = 0
    for send_row in sends_repo.due_now(conn, now.isoformat()):
        cap_result = caps.check(conn, send_row["from_account"])
        if cap_result["hard_blocked"]:
            # Leave the row as "scheduled" (not failed) -- the cap resets
            # tomorrow, so it should be picked up automatically on a future
            # tick once the account is back under the cap.
            continue
        try:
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
