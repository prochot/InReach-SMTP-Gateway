# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Unit tests for the inReach SMTP Gateway."""

import asyncio
import logging
import smtplib
import socket
import unittest
from unittest.mock import AsyncMock, patch

from aiosmtpd.controller import Controller

from inreach_smtp_gateway.email_utils import (
    collect_recipients,
    extract_email_body,
    mask_imei,
    mask_message,
    mask_sender,
    normalize_imei_recipient,
    sanitize_headers,
    sanitize_payload,
)
from inreach_smtp_gateway.smtp_server import MailHandler


class TestRecipients(unittest.TestCase):
    def test_normalize_imei_recipient_lenient(self):
        value = " <123-456-78901234>@example.com "
        self.assertEqual(normalize_imei_recipient(value), "12345678901234")

    def test_normalize_imei_recipient_rejects_short(self):
        self.assertIsNone(normalize_imei_recipient("1234567890123"))

    def test_collect_recipients_dedupes(self):
        rcpt_tos = [
            "12345678901234@example.com",
            "<12345678901234>",
            "invalid",
            "1234-5678-90123456",
        ]
        self.assertEqual(
            collect_recipients(rcpt_tos),
            ["12345678901234", "1234567890123456"],
        )


class TestEmailBody(unittest.TestCase):
    def test_extract_email_body_plain(self):
        raw = b"Subject: Test\r\n\r\nHello world"
        self.assertEqual(extract_email_body(raw).strip(), "Hello world")

    def test_extract_email_body_multipart_prefers_plain(self):
        raw = (
            b"Content-Type: multipart/alternative; boundary=abc\r\n"
            b"\r\n"
            b"--abc\r\n"
            b"Content-Type: text/plain; charset=utf-8\r\n"
            b"\r\n"
            b"Plain text\r\n"
            b"--abc\r\n"
            b"Content-Type: text/html; charset=utf-8\r\n"
            b"\r\n"
            b"<b>Html</b>\r\n"
            b"--abc--\r\n"
        )
        self.assertEqual(extract_email_body(raw).strip(), "Plain text")

    def test_extract_email_body_multipart_fallback(self):
        raw = (
            b"Content-Type: multipart/alternative; boundary=abc\r\n"
            b"\r\n"
            b"--abc\r\n"
            b"Content-Type: text/html; charset=utf-8\r\n"
            b"\r\n"
            b"<b>Html</b>\r\n"
            b"--abc--\r\n"
        )
        self.assertIn("<b>Html</b>", extract_email_body(raw))


class FakeEnvelope:
    def __init__(self, sender, recipients, content):
        self.mail_from = sender
        self.rcpt_tos = recipients
        self.content = content


class TestHandlerValidation(unittest.TestCase):
    def setUp(self):
        self._log_disable_level = logging.root.manager.disable
        logging.disable(logging.CRITICAL)

    def tearDown(self):
        logging.disable(self._log_disable_level)

    def test_handle_data_rejects_no_recipients(self):
        handler = MailHandler(False, False, "user", "pw")
        envelope = FakeEnvelope(
            "sender@example.com",
            [],
            b"Subject: Test\r\n\r\nHello"
        )
        result = asyncio.run(handler.handle_DATA(None, None, envelope))
        self.assertEqual(result, "550 5.1.1 Invalid recipient")

    def test_handle_data_rejects_empty_body(self):
        handler = MailHandler(False, False, "user", "pw")
        envelope = FakeEnvelope(
            "sender@example.com",
            ["123456789012345@example.com"],
            b"Subject: Test\r\n\r\n"
        )
        result = asyncio.run(handler.handle_DATA(None, None, envelope))
        self.assertEqual(result, "550 5.2.0 Empty message")

    def test_handle_data_returns_failure_on_send_error(self):
        handler = MailHandler(False, False, "user", "pw")
        envelope = FakeEnvelope(
            "sender@example.com",
            ["123456789012345@example.com"],
            b"Subject: Test\r\n\r\nHello"
        )
        with patch(
            "inreach_smtp_gateway.smtp_server.send_inreach_message",
            new_callable=AsyncMock
        ) as mock_send:
            mock_send.return_value = False
            result = asyncio.run(handler.handle_DATA(None, None, envelope))
            self.assertEqual(result, "550 5.0.0 Failed to send message")
            mock_send.assert_awaited()

    def test_handle_data_returns_ok_on_success(self):
        handler = MailHandler(False, False, "user", "pw")
        envelope = FakeEnvelope(
            "sender@example.com",
            ["123456789012345@example.com"],
            b"Subject: Test\r\n\r\nHello"
        )
        with patch(
            "inreach_smtp_gateway.smtp_server.send_inreach_message",
            new_callable=AsyncMock
        ) as mock_send:
            mock_send.return_value = True
            result = asyncio.run(handler.handle_DATA(None, None, envelope))
            self.assertEqual(result, "250 Ok")
            mock_send.assert_awaited()


class TestSmtpResponses(unittest.TestCase):
    def _get_free_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            return sock.getsockname()[1]

    def setUp(self):
        self._log_disable_level = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        self.handler = MailHandler(False, False, "user", "pw")
        port = self._get_free_port()
        self.controller = Controller(
            handler=self.handler,
            hostname="127.0.0.1",
            port=port
        )
        try:
            self.controller.start()
        except OSError as e:
            raise unittest.SkipTest(f"SMTP server not available: {e}")

    def tearDown(self):
        if self.controller:
            self.controller.stop()
        logging.disable(self._log_disable_level)

    def _send_mail(self, to_addr, body):
        with smtplib.SMTP(
            self.controller.hostname,
            self.controller.port,
            timeout=5
        ) as client:
            client.sendmail("sender@example.com", [to_addr], body)

    def test_smtp_invalid_recipient_returns_5xx(self):
        with self.assertRaises(smtplib.SMTPDataError) as ctx:
            self._send_mail("not-an-imei@example.com", "Subject: Test\r\n\r\nHi")
        message = ctx.exception.smtp_error
        if isinstance(message, bytes):
            message = message.decode("utf-8", errors="replace")
        self.assertEqual(ctx.exception.smtp_code, 550)
        self.assertIn("5.1.1", message)

    def test_smtp_empty_body_returns_5xx(self):
        with self.assertRaises(smtplib.SMTPDataError) as ctx:
            self._send_mail("123456789012345@example.com", "Subject: Test\r\n\r\n")
        message = ctx.exception.smtp_error
        if isinstance(message, bytes):
            message = message.decode("utf-8", errors="replace")
        self.assertEqual(ctx.exception.smtp_code, 550)
        self.assertIn("5.2.0", message)

    def test_smtp_send_failure_returns_5xx(self):
        with patch(
            "inreach_smtp_gateway.smtp_server.send_inreach_message",
            new_callable=AsyncMock
        ) as mock_send:
            mock_send.return_value = False
            with self.assertRaises(smtplib.SMTPDataError) as ctx:
                self._send_mail(
                    "123456789012345@example.com",
                    "Subject: Test\r\n\r\nHi"
                )
            message = ctx.exception.smtp_error
            if isinstance(message, bytes):
                message = message.decode("utf-8", errors="replace")
            self.assertEqual(ctx.exception.smtp_code, 550)
            self.assertIn("5.0.0", message)
            mock_send.assert_awaited()

    def test_smtp_send_success_returns_250(self):
        with patch(
            "inreach_smtp_gateway.smtp_server.send_inreach_message",
            new_callable=AsyncMock
        ) as mock_send:
            mock_send.return_value = True
            result = self._send_mail(
                "123456789012345@example.com",
                "Subject: Test\r\n\r\nHi"
            )
            self.assertIn(result, (None, {}))
            mock_send.assert_awaited()


class TestLoggingHelpers(unittest.TestCase):
    def test_mask_imei(self):
        self.assertEqual(mask_imei("123456789012345"), "***********2345")
        self.assertEqual(mask_imei("1234"), "****")

    def test_mask_sender(self):
        self.assertEqual(mask_sender("alice@example.com"), "a***@example.com")
        self.assertEqual(mask_sender("not-an-email"), "<redacted>")

    def test_mask_message(self):
        self.assertEqual(mask_message("Hello"), "<redacted 5 chars>")

    def test_sanitize_headers(self):
        headers = {"Authorization": "secret", "Content-Type": "application/json"}
        sanitized = sanitize_headers(headers)
        self.assertEqual(sanitized["Authorization"], "<redacted>")
        self.assertEqual(sanitized["Content-Type"], "application/json")

    def test_sanitize_payload(self):
        payload = {
            "Messages": [
                {
                    "Recipients": ["123456789012345", "2345"],
                    "Sender": "bob@example.com",
                    "Message": "Hello",
                }
            ]
        }
        sanitized = sanitize_payload(payload)
        message = sanitized["Messages"][0]
        self.assertEqual(message["Recipients"][0], "***********2345")
        self.assertEqual(message["Recipients"][1], "****")
        self.assertEqual(message["Sender"], "b***@example.com")
        self.assertEqual(message["Message"], "<redacted 5 chars>")


if __name__ == "__main__":
    unittest.main()
