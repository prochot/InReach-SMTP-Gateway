# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""HTTP client for sending messages to the inReach API."""

import asyncio
import json
import logging
import time

import httpx

from .email_utils import sanitize_headers, sanitize_payload
from .logging_utils import log_event, update_metrics
from .settings import DEFAULT_MAX_WORKERS

HTTP_MAX_RETRIES = 3
HTTP_RETRY_BACKOFF = 0.5
HTTP_RETRY_STATUSES = {429, 500, 502, 503, 504}

_http_client = None
_http_semaphore = None


def init_http_semaphore(max_workers):
    global _http_semaphore
    if _http_semaphore is None:
        _http_semaphore = asyncio.Semaphore(max_workers)


def init_http_client():
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=5.0)
        )
    return _http_client


async def close_http_client():
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None


async def post_inreach_message(email_data, verbose, log_sensitive, dry_run,
    user, pw):
    # Send email body to inReach using IPC_Inbound API
    start_ts = time.monotonic()
    inreach_api_url = \
        'https://explore.garmin.com/IPCInbound/V1/Messaging.svc/Message'
    headers = {
        'Content-Type': 'application/json'
    }
    data = {'Messages': [
        {
            'Recipients': email_data['recipients'],
            'Sender': email_data['sender'],
            'Timestamp': '/Date(' + str(round(time.time() * 1000)) + ')/',
            'Message': email_data['body']
        }
    ]
    }

    if dry_run:
        if verbose:
            body = json.dumps(data) if log_sensitive else \
                json.dumps(sanitize_payload(data))
            fields = {
                'url': inreach_api_url,
                'headers': headers,
                'recipient_count': len(email_data['recipients']),
                'body': body
            }
            if log_sensitive:
                fields['auth_user'] = user
                fields['auth_password'] = pw
            log_event(
                logging.INFO,
                'Dry run: skipping inReach request',
                event='inreach.dry_run',
                fields=fields
            )
        update_metrics(True, (time.monotonic() - start_ts) * 1000.0, True)
        return True

    client = init_http_client()
    max_attempts = HTTP_MAX_RETRIES + 1
    response = None

    for attempt in range(1, max_attempts + 1):
        try:
            response = await client.post(
                inreach_api_url,
                headers=headers,
                json=data,
                auth=(user, pw)
            )
        except httpx.RequestError as e:
            if attempt < max_attempts:
                await asyncio.sleep(HTTP_RETRY_BACKOFF * (2 ** (attempt - 1)))
                continue
            log_event(
                logging.ERROR,
                'Exception sending inReach message',
                event='inreach.error',
                fields={'error': str(e)}
            )
            update_metrics(False, (time.monotonic() - start_ts) * 1000.0, False)
            return False

        if response.status_code in HTTP_RETRY_STATUSES and \
            attempt < max_attempts:
            await asyncio.sleep(HTTP_RETRY_BACKOFF * (2 ** (attempt - 1)))
            continue
        break

    if response is None:
        update_metrics(False, (time.monotonic() - start_ts) * 1000.0, False)
        return False

    if verbose:
        if log_sensitive:
            request_headers = response.request.headers
            request_body = response.request.content
        else:
            request_headers = sanitize_headers(response.request.headers)
            request_body = json.dumps(sanitize_payload(data))
        if isinstance(request_body, (bytes, bytearray)):
            request_body = request_body.decode('utf-8', errors='replace')
        log_event(
            logging.INFO,
            'inReach request',
            event='inreach.request',
            fields={
                'url': inreach_api_url,
                'headers': dict(request_headers),
                'body': request_body,
                'recipient_count': len(email_data['recipients'])
            }
        )
        response_fields: dict[str, object] = {
            'status_code': response.status_code,
            'response_bytes': len(response.content)
        }
        if log_sensitive and response.text:
            response_fields['response_body'] = response.text
        log_event(
            logging.INFO,
            'inReach response',
            event='inreach.response',
            fields=response_fields
        )

    if response.status_code != 200:
        error_fields: dict[str, object] = {'status_code': response.status_code}
        try:
            content = response.json()
        except ValueError:
            error_fields['response_body'] = (
                response.text[:500] if response.text else '<empty>'
            )
            log_event(
                logging.ERROR,
                'inReach error response (non-JSON)',
                event='inreach.error',
                fields=error_fields
            )
            update_metrics(False, (time.monotonic() - start_ts) * 1000.0, False)
            return False
        error_fields.update({
            'description': content.get('Description'),
            'api_message': content.get('Message'),
            'code': content.get('Code'),
            'url': content.get('URL')
        })
        log_event(
            logging.ERROR,
            'inReach error response',
            event='inreach.error',
            fields=error_fields
        )
        update_metrics(False, (time.monotonic() - start_ts) * 1000.0, False)
        return False

    update_metrics(True, (time.monotonic() - start_ts) * 1000.0, False)
    return True


async def send_inreach_message(email_data, verbose, log_sensitive, dry_run,
    user, pw):
    semaphore = _http_semaphore
    if semaphore is None:
        init_http_semaphore(DEFAULT_MAX_WORKERS)
        semaphore = _http_semaphore
    assert semaphore is not None
    async with semaphore:
        return await post_inreach_message(
            email_data,
            verbose,
            log_sensitive,
            dry_run,
            user,
            pw
        )
