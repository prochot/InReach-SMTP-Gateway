# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Logging helpers including JSON formatting and log file rotation."""

import json
import logging
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_LOG_FILE = 'logs/inreach-{date}.log'
LOG_DATE_FORMAT = '%Y-%m-%d'


class JsonFormatter(logging.Formatter):
    def format(self, record):
        timestamp = datetime.fromtimestamp(
            record.created,
            tz=timezone.utc
        ).isoformat(timespec='seconds').replace('+00:00', 'Z')
        payload = {
            'ts': timestamp,
            'level': record.levelname,
            'message': record.getMessage(),
            'logger': record.name,
            'module': record.module,
            'line': record.lineno
        }
        event = getattr(record, 'event', None)
        if event:
            payload['event'] = event
        fields = getattr(record, 'fields', None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info:
            payload['exception'] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True)


class DateStampedFileHandler(logging.FileHandler):
    def __init__(self, log_file, **kwargs):
        self._log_file_template = log_file
        self._current_date = self._current_date_str()
        filename = self._render_log_path(self._current_date)
        self._ensure_dir(filename)
        super().__init__(filename, **kwargs)

    def emit(self, record):
        self.acquire()
        try:
            current_date = self._current_date_str()
            if current_date != self._current_date:
                self._current_date = current_date
                filename = self._render_log_path(current_date)
                self._ensure_dir(filename)
                if self.stream:
                    self.stream.close()
                self.baseFilename = os.fspath(Path(filename).resolve())
                self.stream = self._open()
            super().emit(record)
        finally:
            self.release()

    def _current_date_str(self):
        return datetime.now(timezone.utc).strftime(LOG_DATE_FORMAT)

    def _render_log_path(self, date_str):
        if '{date}' in self._log_file_template:
            return self._log_file_template.format(date=date_str)
        path = Path(self._log_file_template)
        if path.suffix:
            return str(path.with_name(f'{path.stem}-{date_str}{path.suffix}'))
        return f'{self._log_file_template}-{date_str}'

    def _ensure_dir(self, filename):
        log_dir = Path(filename).parent
        if log_dir and not log_dir.exists():
            log_dir.mkdir(parents=True, exist_ok=True)


def log_event(level, message, event=None, fields=None):
    extra = {}
    if event:
        extra['event'] = event
    if isinstance(fields, dict) and fields:
        extra['fields'] = fields
    logging.log(level, message, extra=extra)


def build_log_handler(log_format, log_file):
    log_path = log_file or DEFAULT_LOG_FILE
    try:
        handler = DateStampedFileHandler(
            log_path,
            encoding='utf-8'
        )
    except OSError as e:
        print(f'Failed to open log file "{log_path}": {e}', file=sys.stderr)
        handler = logging.StreamHandler()

    if log_format == 'json':
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s %(message)s'
        ))
    return handler


_metrics_lock = threading.Lock()
_metrics = {
    'total': 0,
    'success': 0,
    'failure': 0,
    'dry_run': 0,
    'latency_ms_total': 0.0,
    'latency_ms_max': 0.0,
    'latency_ms_min': None
}


def update_metrics(success, duration_ms, dry_run):
    with _metrics_lock:
        _metrics['total'] += 1
        if success:
            _metrics['success'] += 1
        else:
            _metrics['failure'] += 1
        if dry_run:
            _metrics['dry_run'] += 1
        _metrics['latency_ms_total'] += duration_ms
        _metrics['latency_ms_max'] = max(
            _metrics['latency_ms_max'],
            duration_ms
        )
        if _metrics['latency_ms_min'] is None:
            _metrics['latency_ms_min'] = duration_ms
        else:
            _metrics['latency_ms_min'] = min(
                _metrics['latency_ms_min'],
                duration_ms
            )
        avg = _metrics['latency_ms_total'] / max(_metrics['total'], 1)
        fields = {
            'total': _metrics['total'],
            'success': _metrics['success'],
            'failure': _metrics['failure'],
            'dry_run': _metrics['dry_run'],
            'duration_ms': round(duration_ms, 2),
            'avg_latency_ms': round(avg, 2),
            'min_latency_ms': round(_metrics['latency_ms_min'] or 0.0, 2),
            'max_latency_ms': round(_metrics['latency_ms_max'], 2)
        }
    log_event(
        logging.INFO,
        'Metrics per message',
        event='metrics.per_message',
        fields=fields
    )
