import smtplib
from email.message import EmailMessage

def build_message(*, from_addr, to_email, cc_email, bcc_email, subject,
                   body_html, body_text, message_id, in_reply_to=None,
                   attachments=()) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to_email
    if cc_email:
        msg["Cc"] = cc_email
    if bcc_email:
        msg["Bcc"] = bcc_email
    msg["Subject"] = subject
    msg["Message-ID"] = message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to

    msg.set_content(body_text or "")
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    for filename, content, content_type in attachments:
        maintype, _, subtype = (content_type or "application/octet-stream").partition("/")
        msg.add_attachment(content, maintype=maintype or "application", subtype=subtype or "octet-stream", filename=filename)

    return msg

def send(conn_settings: dict, message: EmailMessage) -> None:
    with smtplib.SMTP(conn_settings["smtp_host"], conn_settings["smtp_port"]) as smtp:
        smtp.starttls()
        smtp.login(conn_settings["email"], conn_settings["app_password"])
        smtp.send_message(message)
