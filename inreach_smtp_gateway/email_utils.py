# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Email parsing, normalization, and redaction helpers."""

import logging


def normalize_imei_recipient(value):
    recipient = value.strip()
    if recipient.startswith('<') and recipient.endswith('>'):
        recipient = recipient[1:-1].strip()
    if '@' in recipient:
        recipient = recipient.split('@', 1)[0]
    digits = ''.join(ch for ch in recipient if ch.isdigit())
    if 14 <= len(digits) <= 16:
        return digits
    return None


def collect_recipients(rcpt_tos):
    recipients = []
    seen = set()
    for rcpt in (rcpt_tos or []):
        normalized = normalize_imei_recipient(rcpt)
        if normalized and normalized not in seen:
            recipients.append(normalized)
            seen.add(normalized)
    return recipients


def extract_email_body(raw_content):
    if not raw_content:
        return ''
    if isinstance(raw_content, bytes):
        raw_bytes = raw_content
    elif isinstance(raw_content, bytearray):
        raw_bytes = bytes(raw_content)
    elif isinstance(raw_content, str):
        raw_bytes = raw_content.encode('utf-8', errors='replace')
    else:
        raw_bytes = str(raw_content).encode('utf-8', errors='replace')
    try:
        from email import policy
        from email.parser import BytesParser
        msg = BytesParser(policy=policy.default).parsebytes(raw_bytes)
    except Exception as e:
        logging.error('Failed to parse email content: %s', e)
        return raw_bytes.decode('utf-8', errors='replace')
    text = ''
    if msg.is_multipart():
        plain_text = None
        fallback_text = None
        for part in msg.walk():
            if part.get_content_maintype() == 'multipart':
                continue
            part_text = extract_part_text(part)
            if not part_text:
                continue
            if part.get_content_type() == 'text/plain':
                plain_text = part_text
                break
            if fallback_text is None and part.get_content_type().startswith('text/'):
                fallback_text = part_text
        text = plain_text or fallback_text or ''
    else:
        try:
            text = msg.get_content()
        except Exception:
            payload = msg.get_payload(decode=True)
            text = decode_payload(
                payload,
                msg.get_content_charset() or 'utf-8'
            )
    return text or ''


def decode_payload(payload, charset):
    if isinstance(payload, (bytes, bytearray)):
        return bytes(payload).decode(charset, errors='replace')
    if isinstance(payload, str):
        return payload
    return ''


def extract_part_text(part):
    try:
        return part.get_content()
    except Exception:
        payload = part.get_payload(decode=True)
        return decode_payload(
            payload,
            part.get_content_charset() or 'utf-8'
        )


def mask_imei(value):
    if not value:
        return value
    if len(value) <= 4:
        return '*' * len(value)
    return '*' * (len(value) - 4) + value[-4:]


def mask_sender(value):
    if not value:
        return value
    if '@' not in value:
        return '<redacted>'
    local, domain = value.split('@', 1)
    local_mask = (local[:1] + '***') if local else '***'
    return f'{local_mask}@{domain}'


def mask_message(value):
    if not value:
        return value
    return f'<redacted {len(value)} chars>'


def sanitize_headers(headers):
    redacted = dict(headers)
    for key in list(redacted.keys()):
        if key.lower() in ('authorization', 'proxy-authorization'):
            redacted[key] = '<redacted>'
    return redacted


def sanitize_payload(payload):
    if not isinstance(payload, dict):
        return payload
    safe = dict(payload)
    messages = payload.get('Messages')
    if isinstance(messages, list):
        safe_messages = []
        for message in messages:
            if not isinstance(message, dict):
                safe_messages.append(message)
                continue
            safe_message = dict(message)
            if 'Recipients' in message:
                recipients = message['Recipients']
                if isinstance(recipients, list):
                    safe_message['Recipients'] = [
                        mask_imei(str(r)) for r in recipients
                    ]
                else:
                    safe_message['Recipients'] = mask_imei(str(recipients))
            if 'Sender' in message:
                safe_message['Sender'] = mask_sender(str(message['Sender']))
            if 'Message' in message:
                safe_message['Message'] = mask_message(str(message['Message']))
            safe_messages.append(safe_message)
        safe['Messages'] = safe_messages
    return safe
