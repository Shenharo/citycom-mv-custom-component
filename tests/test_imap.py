"""Tests for reading the code from Citycom's email."""

import email
import ssl
from datetime import UTC, datetime
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import format_datetime
from unittest.mock import MagicMock, patch

import pytest

from custom_components.citycom_mv_water_meter import imap
from custom_components.citycom_mv_water_meter.imap import (
    ImapSettings,
    extract_code,
    find_code,
)

# Body of a "קוד אימות CityCom" email from citycom@gaon.com (made-up code).
HTML = (
    '<div style="width:700px;padding:30px 20px">'
    '<h1 style="font-size:48px">קוד אימות CityCom</h1>'
    '<p style="font-size:24px">קוד האימות שלך הוא: <b>482915</b><br>'
    "הקוד תקף ל - 10 דקות. אם לא ביקשת קוד זה, התעלם מהודעה זו.</p>"
    "<p>נוצר על ידי City Com</p></div>"
)


def _parse(msg):
    return email.message_from_bytes(msg.as_bytes())


def test_html_email():
    msg = MIMEMultipart("alternative")
    msg["Subject"] = Header("קוד אימות CityCom", "utf-8").encode()
    msg["From"] = "CityCom <citycom@gaon.com>"
    msg.attach(MIMEText(HTML, "html", "utf-8"))
    assert extract_code(_parse(msg)) == "482915"


def test_plain_email():
    msg = MIMEText(
        "קוד האימות שלך הוא: 482915\nהקוד תקף ל - 10 דקות.", "plain", "utf-8"
    )
    assert extract_code(_parse(msg)) == "482915"


def test_english_wording():
    msg = MIMEText("Your verification code is: 4821. It expires in 10 minutes.")
    assert extract_code(_parse(msg)) == "4821"


def test_no_code():
    msg = MIMEText("שלום, החשבון שלך עודכן ב-27/10/2026.", "plain", "utf-8")
    assert extract_code(_parse(msg)) is None


SETTINGS = ImapSettings(
    "imap.example", 993, "me@example.com", "pw", "INBOX", "citycom@gaon.com"
)


def _code_mail(sender, code):
    msg = MIMEText(f"קוד האימות שלך הוא: {code}", "plain", "utf-8")
    msg["From"] = sender
    msg["Date"] = format_datetime(datetime.now(UTC))
    return msg.as_bytes()


def _find(*mails):
    """Run find_code against a mailbox holding these emails, oldest first."""
    client = MagicMock()
    client.select.return_value = ("OK", [b"1"])
    numbers = " ".join(str(n) for n in range(len(mails))).encode()
    client.search.return_value = ("OK", [numbers])
    client.fetch.side_effect = lambda num, _: ("OK", [(b"", mails[int(num)])])
    with patch.object(imap.imaplib, "IMAP4_SSL", return_value=client) as connect:
        return find_code(SETTINGS, datetime.now(UTC)), connect


def test_the_mail_servers_certificate_is_checked():
    _, connect = _find()
    context = connect.call_args.kwargs["ssl_context"]
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname is True


@pytest.mark.parametrize(
    "sender",
    [
        '"citycom@gaon.com" <someone@evil.example>',
        "citycom@gaon.com.evil.example",
        "xcitycom@gaon.com",
    ],
)
def test_a_code_from_someone_else_is_ignored(sender):
    code, _ = _find(
        _code_mail("CityCom <citycom@gaon.com>", "482915"), _code_mail(sender, "666666")
    )
    assert code == "482915"


def test_the_library_does_not_print_responses(capsys):
    """citycom-mv-api would print whole responses, tokens included, to stderr."""
    from citycom_mv_api import commons
    from loguru import logger

    lines = []
    handler = logger.add(lines.append, level="TRACE")
    try:
        commons.logger.debug("from this test")
        namespace = {"logger": logger, "__name__": "citycom_mv_api.commons"}
        exec("logger.debug('from the library')", namespace)  # noqa: S102
    finally:
        logger.remove(handler)
    assert not any("from the library" in line for line in lines)
