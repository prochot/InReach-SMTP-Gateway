# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Configuration loading and validation helpers."""

import ipaddress
import json
import logging
import socket
from pathlib import Path

from .logging_utils import log_event


def load_config(path):
    config_path = Path(path)
    try:
        data = json.loads(config_path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        logging.error('Invalid JSON in config file %s: %s', config_path, e)
        return {}
    if not isinstance(data, dict):
        logging.error('Invalid config file %s: expected a JSON object',
            config_path)
        return {}
    return data


def select_setting(arg_value, env_value, config_value):
    for value, source in (
        (arg_value, 'arg'),
        (env_value, 'env'),
        (config_value, 'config')
    ):
        if value is not None and value != '':
            return value, source
    return None, None


def parse_int_setting(value, label):
    try:
        return int(value)
    except (TypeError, ValueError):
        logging.error('Invalid %s: %s', label, value)
        return None


def parse_bool_setting(value, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ('1', 'true', 'yes', 'y', 'on'):
            return True
        if normalized in ('0', 'false', 'no', 'n', 'off'):
            return False
    logging.error('Invalid %s: %s', label, value)
    return None


def validate_healthcheck(host_ip, smtp_port, max_body_length, max_workers,
    log_format, user, pw, do_bind_test):
    errors = []
    if log_format not in ('json', 'text'):
        errors.append(f'Invalid log format: {log_format}')
    if max_body_length <= 0:
        errors.append('Max body length must be a positive integer')
    if max_workers <= 0:
        errors.append('Max workers must be a positive integer')
    if smtp_port < 1 or smtp_port > 65535:
        errors.append('SMTP port must be between 1 and 65535')
    if not user or not pw:
        errors.append('Missing inReach credentials')
    if host_ip:
        try:
            ipaddress.ip_address(host_ip)
        except ValueError:
            errors.append(f'Invalid SMTP host: {host_ip}')
    if do_bind_test:
        try:
            family = socket.AF_INET6 if ':' in host_ip else socket.AF_INET
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.bind((host_ip or '', smtp_port))
        except OSError as e:
            errors.append(f'Bind test failed: {e}')

    status = 'ok' if not errors else 'error'
    log_event(
        logging.INFO if not errors else logging.ERROR,
        'Healthcheck result',
        event='healthcheck',
        fields={'status': status, 'errors': errors}
    )
    return 0 if not errors else 1
