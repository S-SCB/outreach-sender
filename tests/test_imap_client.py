# tests/test_imap_client.py
from unittest.mock import MagicMock, patch
from app.email_sender import imap_client

RAW_EMAIL = (
    b"From: sender@x.com\r\n"
    b"Subject: Re: Hello\r\n"
    b"Message-ID: <reply@x.com>\r\n"
    b"In-Reply-To: <original@mail>\r\n"
    b"References: <original@mail>\r\n"
    b"Date: Mon, 1 Jan 2026 09:00:00 +0000\r\n"
    b"Content-Type: text/plain\r\n\r\n"
    b"Thanks for reaching out!"
)

def test_fetch_new_messages_parses_headers_and_body():
    with patch("app.email_sender.imap_client.imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.search.return_value = ("OK", [b"5"])
        mock_imap.fetch.return_value = ("OK", [(b"5 (RFC822 {123}", RAW_EMAIL)])

        results = imap_client.fetch_new_messages(
            {"imap_host": "imap.gmail.com", "imap_port": 993,
             "email": "a@gmail.com", "app_password": "secret"},
            last_uid=4,
        )

        assert len(results) == 1
        msg = results[0]
        assert msg["uid"] == 5
        assert msg["from_addr"] == "sender@x.com"
        assert msg["subject"] == "Re: Hello"
        assert msg["in_reply_to"] == "<original@mail>"
        assert "Thanks for reaching out" in msg["snippet"]
        assert msg["attachments"] == []
        mock_imap.login.assert_called_once_with("a@gmail.com", "secret")

RAW_EMAIL_WITH_ATTACHMENT = (
    b"From: sender@x.com\r\n"
    b"Subject: My resume\r\n"
    b"Message-ID: <withatt@x.com>\r\n"
    b"Date: Mon, 1 Jan 2026 09:00:00 +0000\r\n"
    b'Content-Type: multipart/mixed; boundary="BOUNDARY"\r\n\r\n'
    b"--BOUNDARY\r\n"
    b"Content-Type: text/plain\r\n\r\n"
    b"Please see attached.\r\n"
    b"--BOUNDARY\r\n"
    b'Content-Type: application/pdf; name="resume.pdf"\r\n'
    b'Content-Disposition: attachment; filename="resume.pdf"\r\n'
    b"Content-Transfer-Encoding: base64\r\n\r\n"
    b"JVBERi0xLjQgZmFrZQ==\r\n"
    b"--BOUNDARY--\r\n"
)

def test_fetch_new_messages_extracts_attachments():
    with patch("app.email_sender.imap_client.imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.search.return_value = ("OK", [b"7"])
        mock_imap.fetch.return_value = ("OK", [(b"7 (RFC822 {321}", RAW_EMAIL_WITH_ATTACHMENT)])

        results = imap_client.fetch_new_messages(
            {"imap_host": "imap.gmail.com", "imap_port": 993,
             "email": "a@gmail.com", "app_password": "secret"},
            last_uid=6,
        )

        assert len(results) == 1
        attachments = results[0]["attachments"]
        assert len(attachments) == 1
        filename, content, content_type = attachments[0]
        assert filename == "resume.pdf"
        assert content_type == "application/pdf"
        assert content.startswith(b"%PDF")

def test_fetch_new_messages_returns_empty_when_no_new_uids():
    with patch("app.email_sender.imap_client.imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        mock_imap.search.return_value = ("OK", [b""])
        results = imap_client.fetch_new_messages(
            {"imap_host": "imap.gmail.com", "imap_port": 993,
             "email": "a@gmail.com", "app_password": "secret"},
            last_uid=10,
        )
        assert results == []

def test_fetch_new_messages_filters_out_stale_uids_at_or_below_last_seen():
    with patch("app.email_sender.imap_client.imaplib.IMAP4_SSL") as mock_imap_cls:
        mock_imap = MagicMock()
        mock_imap_cls.return_value = mock_imap
        # Server echoes back the already-seen UID instead of an empty range.
        mock_imap.search.return_value = ("OK", [b"10"])
        results = imap_client.fetch_new_messages(
            {"imap_host": "imap.gmail.com", "imap_port": 993,
             "email": "a@gmail.com", "app_password": "secret"},
            last_uid=10,
        )
        assert results == []
        mock_imap.fetch.assert_not_called()
