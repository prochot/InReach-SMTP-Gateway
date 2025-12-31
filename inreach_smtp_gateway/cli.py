# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Command-line interface for the inReach SMTP Gateway."""

import argparse
import asyncio
import ipaddress
import logging
import os
import sys

from aiosmtpd.controller import Controller

from .config import (
    load_config,
    parse_bool_setting,
    parse_int_setting,
    select_setting,
    validate_healthcheck
)
from .http_client import close_http_client, init_http_semaphore
from .logging_utils import build_log_handler
from .settings import DEFAULT_MAX_WORKERS
from .smtp_server import MailHandler


async def main():
    # Parse command-line arguments
    parser = argparse.ArgumentParser(
        description='SMTP server for inReach messaging'
    )
    parser.add_argument('-v', '--verbose', action='store_true',
        help='Enable verbose logging')
    parser.add_argument('-ip', '--ip_address',
        help='Set IP address SMTP server will listen on')
    parser.add_argument('-P', '--port', type=int,
        help='SMTP port (default: 25)')
    parser.add_argument('-u', '--user',
        help='inReach service username')
    parser.add_argument('-p', '--password',
        help='inReach service password')
    parser.add_argument('-c', '--config',
        help='Path to config.json (default: config.json)')
    parser.add_argument('--max-body-length', type=int,
        help='Maximum message length (default: 160)')
    parser.add_argument('--max-workers', type=int,
        help=f'Max thread workers (default: {DEFAULT_MAX_WORKERS})')
    parser.add_argument('--log-format', choices=['json', 'text'],
        help='Log format (default: json)')
    parser.add_argument('--dry-run', action='store_true', default=None,
        help='Skip inReach API calls and log only')
    parser.add_argument('--healthcheck', action='store_true',
        help='Validate configuration and exit')
    parser.add_argument('--healthcheck-bind', action='store_true',
        help='Perform bind test during healthcheck')
    parser.add_argument('--log-file',
        help='Write logs to a file instead of stdout')
    parser.add_argument('--no-log', action='store_true',
        help='Disable logging output')
    parser.add_argument('-ls', '--log-sensitive', action='store_true',
        help='Log credentials and IMEI/message content (verbose only)')
    args = parser.parse_args()

    config_path = args.config or os.getenv('INREACH_CONFIG') or 'config.json'
    config = load_config(config_path)

    raw_log_format, log_source = select_setting(
        args.log_format,
        os.getenv('INREACH_LOG_FORMAT'),
        config.get('log_format')
    )
    log_format = str(raw_log_format or 'json').strip().lower()
    if log_format not in ('json', 'text'):
        print(
            f'Invalid log format ({log_source}): {raw_log_format}',
            file=sys.stderr
        )
        return 1

    raw_log_file, log_file_source = select_setting(
        args.log_file,
        os.getenv('INREACH_LOG_FILE'),
        config.get('log_file')
    )
    log_file = raw_log_file or None

    # Initialize logging based on verbose flag
    if args.no_log:
        logging.disable(logging.CRITICAL)
    else:
        log_level = logging.DEBUG if args.verbose else logging.INFO
        handler = build_log_handler(log_format, log_file)
        logging.basicConfig(level=log_level, handlers=[handler], force=True)

    raw_host, host_source = select_setting(
        args.ip_address,
        os.getenv('INREACH_SMTP_HOST'),
        config.get('smtp_host')
    )
    host_ip = ''
    if raw_host:
        try:
            host_ip = ipaddress.ip_address(raw_host).exploded
        except ValueError as e:
            logging.error(
                'Invalid SMTP server address (%s): %s',
                host_source,
                raw_host
            )
            logging.error('Address error: %s', e)
            return 1

    raw_port, port_source = select_setting(
        args.port,
        os.getenv('INREACH_SMTP_PORT'),
        config.get('smtp_port')
    )
    if raw_port is None:
        smtp_port = 25
    else:
        smtp_port = parse_int_setting(raw_port, f'smtp port ({port_source})')
        if smtp_port is None or not 1 <= smtp_port <= 65535:
            logging.error('SMTP port must be between 1 and 65535')
            return 1

    raw_max_body, max_source = select_setting(
        args.max_body_length,
        os.getenv('INREACH_MAX_BODY_LENGTH'),
        config.get('max_body_length')
    )
    if raw_max_body is None:
        max_body_length = 160
    else:
        max_body_length = parse_int_setting(
            raw_max_body,
            f'max body length ({max_source})'
        )
        if max_body_length is None or max_body_length <= 0:
            logging.error('Max body length must be a positive integer')
            return 1

    raw_max_workers, workers_source = select_setting(
        args.max_workers,
        os.getenv('INREACH_MAX_WORKERS'),
        config.get('max_workers')
    )
    if raw_max_workers is None:
        max_workers = DEFAULT_MAX_WORKERS
    else:
        max_workers = parse_int_setting(
            raw_max_workers,
            f'max workers ({workers_source})'
        )
        if max_workers is None or max_workers <= 0:
            logging.error('Max workers must be a positive integer')
            return 1

    raw_dry_run, dry_run_source = select_setting(
        args.dry_run,
        os.getenv('INREACH_DRY_RUN'),
        config.get('dry_run')
    )
    if raw_dry_run is None:
        dry_run = False
    else:
        dry_run = parse_bool_setting(
            raw_dry_run,
            f'dry run ({dry_run_source})'
        )
        if dry_run is None:
            return 1

    # Set username and password from args, env vars, or config file
    user = args.user or os.getenv('INREACH_USER') \
        or config.get('inreach_user')
    pw = args.password or os.getenv('INREACH_PASSWORD') \
        or config.get('inreach_password')
    if not user or not pw:
        logging.error('Missing inReach credentials. Set --user/--password, '
            'INREACH_USER/INREACH_PASSWORD, or %s', config_path)
        return 1

    if args.healthcheck:
        return validate_healthcheck(
            host_ip,
            smtp_port,
            max_body_length,
            max_workers,
            log_format,
            user,
            pw,
            args.healthcheck_bind
        )

    init_http_semaphore(max_workers)

    # Instantiate the SMTP server controller object
    mail_handler = MailHandler(
        args.verbose,
        args.log_sensitive,
        user,
        pw,
        max_body_length=max_body_length,
        dry_run=dry_run
    )
    server = Controller(handler=mail_handler, hostname=host_ip, port=smtp_port)

    try:
        server.start()
        if not server.hostname:
            print('SMTP server listening on all interfaces on port',
                server.port)
        else:
            print('SMTP server listening at address', server.hostname,
                'on port', server.port)
        print('inReach username:', user)
        await asyncio.Future()  # Run forever
    except KeyboardInterrupt:
        # Handle keyboard interrupt (Ctrl+C)
        print('\nStopping SMTP server...')
    finally:
        server.stop()
        await close_http_client()
    return 0
