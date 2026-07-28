from unittest.mock import MagicMock, patch
from app.email_sender import smtp_client

def test_build_message_sets_headers_and_body():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Hello", body_html="<p>Hi</p>", body_text="Hi",
        message_id="<test@mail>",
    )
    assert msg["Subject"] == "Hello"
    assert msg["From"] == "a@gmail.com"
    assert msg["To"] == "x@y.com"
    assert msg["Message-ID"] == "<test@mail>"
    assert msg.get_body(preferencelist=("html",)).get_content().strip() == "<p>Hi</p>"

def test_build_message_sets_in_reply_to():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Re: Hello", body_html="<p>Hi</p>", body_text="Hi",
        message_id="<test2@mail>", in_reply_to="<test@mail>",
    )
    assert msg["In-Reply-To"] == "<test@mail>"
    assert msg["References"] == "<test@mail>"

def test_build_message_includes_attachment():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Hi", body_html="<p>Hi</p>", body_text="Hi", message_id="<t@mail>",
        attachments=[("resume.pdf", b"%PDF-1.4 fake", "application/pdf")],
    )
    filenames = [part.get_filename() for part in msg.iter_attachments()]
    assert "resume.pdf" in filenames

def test_send_calls_smtp_login_and_send_message():
    msg = smtp_client.build_message(
        from_addr="a@gmail.com", to_email="x@y.com", cc_email=None, bcc_email=None,
        subject="Hi", body_html="<p>Hi</p>", body_text="Hi", message_id="<t@mail>",
    )
    with patch("app.email_sender.smtp_client.smtplib.SMTP") as mock_smtp_cls:
        mock_smtp = MagicMock()
        mock_smtp_cls.return_value.__enter__.return_value = mock_smtp
        smtp_client.send(
            {"smtp_host": "smtp.gmail.com", "smtp_port": 587,
             "email": "a@gmail.com", "app_password": "secret"},
            msg,
        )
        mock_smtp.starttls.assert_called_once()
        mock_smtp.login.assert_called_once_with("a@gmail.com", "secret")
        mock_smtp.send_message.assert_called_once_with(msg)
