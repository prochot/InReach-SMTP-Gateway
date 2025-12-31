# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Legacy entry point for the inReach SMTP Gateway."""

import asyncio

from inreach_smtp_gateway.cli import main


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()) or 0)
