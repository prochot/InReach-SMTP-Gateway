# InReach SMTP Gateway

SMTP server that receives email messages and relays them to the Garmin inReach
IPCInbound Messaging API. Useful for systems that can only send SMTP
but need to send inReach messages.

## Features

- Accepts SMTP messages and forwards them to the inReach REST API
- Supports multiple recipients in a single message
- Normalizes IMEI recipients (digits only, 14-16 length accepted)
- Truncates message body to a configurable length (default 160 characters)
- Optional verbose logging for troubleshooting (redacted by default)

## Requirements

- Python 3.12
- Network access to the inReach API endpoint

## Setup

Create a virtual environment and install dependencies:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configuration

Credentials can be provided via command-line flags, environment variables,
or a config file. Precedence is:

1. CLI arguments (`--user`, `--password`)
2. Environment variables (`INREACH_USER`, `INREACH_PASSWORD`)
3. `config.json` (or `INREACH_CONFIG`)

SMTP host/port, max body length, max workers, log format, dry run, and log file
follow the same precedence.

Create a config file:

```powershell
Copy-Item config.example.json config.json
```

Then edit `config.json` (required keys are `inreach_user` and
`inreach_password`):

```json
{
  "inreach_user": "YOUR_USERNAME",
  "inreach_password": "YOUR_PASSWORD",
  "smtp_host": "0.0.0.0",
  "smtp_port": 25,
  "max_body_length": 160,
  "max_workers": 4,
  "log_format": "json",
  "dry_run": false,
  "log_file": "logs\\inreach-{date}.log"
}
```

Optional environment variables:

```powershell
$env:INREACH_USER="YOUR_USERNAME"
$env:INREACH_PASSWORD="YOUR_PASSWORD"
$env:INREACH_CONFIG="C:\\path\\to\\config.json"
$env:INREACH_SMTP_HOST="0.0.0.0"
$env:INREACH_SMTP_PORT="25"
$env:INREACH_MAX_BODY_LENGTH="160"
$env:INREACH_MAX_WORKERS="4"
$env:INREACH_LOG_FORMAT="json"
$env:INREACH_DRY_RUN="false"
$env:INREACH_LOG_FILE="logs\\inreach-{date}.log"
```

## Usage

Basic run:

```powershell
.\.venv\Scripts\python.exe -m inreach_smtp_gateway
```

Legacy entrypoint:

```powershell
.\.venv\Scripts\python.exe .\InReach_SMTP_Gateway.py
```

Common options:

```powershell
.\.venv\Scripts\python.exe -m inreach_smtp_gateway `
  --verbose `
  --ip_address 0.0.0.0 `
  --config .\config.json
```

Flags:

- `-v`, `--verbose`: enable debug logging
- `--log-sensitive`: include credentials, IMEIs, and response body in verbose logs
- `-ip`, `--ip_address`: bind to a specific IP (default: all interfaces)
- `-P`, `--port`: SMTP port (default: 25)
- `-u`, `--user`: inReach username
- `-p`, `--password`: inReach password
- `-c`, `--config`: config file path (default: `config.json`)
- `--max-body-length`: maximum message length (default: 160)
- `--max-workers`: maximum worker threads (default: 4)
- `--log-format`: `json` (default) or `text`
- `--dry-run`: skip inReach API calls and log only
- `--log-file`: write logs to a file instead of stdout (`{date}` is supported)
- `--no-log`: disable logging output
- `--healthcheck`: validate config and exit
- `--healthcheck-bind`: include a bind test in healthcheck

Note: The server listens on port 25 by default. On Windows, binding to port 25
may require elevated privileges or firewall configuration.

## Logging

Logs are JSON by default for easier parsing in restricted environments and are
written to `logs/inreach-YYYY-MM-DD.log` by default. To use plain text logging,
pass `--log-format text` or set `INREACH_LOG_FORMAT=text`. To disable logging,
pass `--no-log`.

Sample JSON log (redacted by default):

```json
{"ts":"2025-01-01T12:00:00Z","level":"INFO","event":"smtp.received","message":"Received email","sender":"a***@example.com","recipients":["***********2345"],"body":"<redacted 12 chars>","logger":"root","module":"smtp_server","line":75}
```

Per-message metrics log:

```json
{"ts":"2025-01-01T12:00:30Z","level":"INFO","event":"metrics.per_message","message":"Metrics per message","total":12,"success":11,"failure":1,"dry_run":0,"duration_ms":155.4,"avg_latency_ms":182.5,"min_latency_ms":140.1,"max_latency_ms":312.8,"logger":"root","module":"http_client","line":120}
```

## Message handling

- The SMTP recipient is expected to be the IMEI (digits), optionally formatted
  as an email address (e.g., `123456789012345@somedomain.com`).
- Multiple recipients are accepted and passed to the API as an array.
- Message body is extracted as plain text when available and truncated to
  the configured maximum length (default 160 characters).

## Tests

Run unit tests:

```powershell
.\.venv\Scripts\python.exe -m tests
```

## Security considerations

- Store credentials in `config.json` or environment variables and avoid
  committing secrets.
- `--log-sensitive` will log credentials, IMEIs, and message content; use it
  only for short-term debugging.
- Port 25 may require elevated privileges and firewall rules depending on your
  environment.

## Release notes

- `config.json` is ignored by git to avoid committing secrets.

## License

MIT License. See `LICENSE`.
