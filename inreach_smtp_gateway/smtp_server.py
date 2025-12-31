# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""SMTP server handler and message processing pipeline."""

import logging

from .email_utils import (
    collect_recipients,
    extract_email_body,
    mask_imei,
    mask_message,
    mask_sender
)
from .http_client import send_inreach_message
from .logging_utils import log_event


class MailHandler:

    def __init__(self, verbose, log_sensitive, user, pw,
        max_body_length=160, dry_run=False):
        # Flag for verbose logging
        self.verbose = verbose
        self.log_sensitive = log_sensitive
        self.user = user
        self.pw = pw
        self.max_body_length = max_body_length
        self.dry_run = dry_run

    async def handle_DATA(self, server, session, envelope):
        email_data = await receive_email(envelope, self.max_body_length)

        if not email_data['recipients']:
            fields = {
                'sender': (
                    email_data['sender']
                    if self.log_sensitive
                    else mask_sender(email_data['sender'])
                ),
                'recipient_count': 0
            }
            log_event(
                logging.ERROR,
                'No valid recipient IMEI found',
                event='smtp.reject',
                fields=fields
            )
            return '550 5.1.1 Invalid recipient'
        if not email_data['body'].strip():
            fields = {
                'sender': (
                    email_data['sender']
                    if self.log_sensitive
                    else mask_sender(email_data['sender'])
                ),
                'recipient_count': len(email_data['recipients']),
                'body_length': len(email_data['body'])
            }
            log_event(
                logging.ERROR,
                'Empty email body',
                event='smtp.reject',
                fields=fields
            )
            return '550 5.2.0 Empty message'

        if self.verbose:
            if self.log_sensitive:
                fields = {
                    'sender': email_data['sender'],
                    'recipients': email_data['recipients'],
                    'body': email_data['body']
                }
            else:
                fields = {
                    'sender': mask_sender(email_data['sender']),
                    'recipients': [
                        mask_imei(r) for r in email_data['recipients']
                    ],
                    'body': mask_message(email_data['body'])
                }
            log_event(
                logging.INFO,
                'Received email',
                event='smtp.received',
                fields=fields
            )

        success = await send_inreach_message(
            email_data,
            self.verbose,
            self.log_sensitive,
            self.dry_run,
            self.user,
            self.pw
        )

        if self.verbose:
            fields = {
                'recipient_count': len(email_data['recipients']),
                'success': success
            }
            log_event(
                logging.INFO if success else logging.ERROR,
                'Sent message to inReach' if success else
                'Failed to send message to inReach',
                event='inreach.send',
                fields=fields
            )

        if success:
            return '250 Ok'
        else:
            return '550 5.0.0 Failed to send message'


async def receive_email(envelope, max_body_length=160):
    # Extract email information
    sender = envelope.mail_from
    recipients = collect_recipients(envelope.rcpt_tos)
    body = extract_email_body(envelope.content)[:max_body_length]

    return {
        'sender': sender,
        'recipients': recipients,
        'body': body
    }
