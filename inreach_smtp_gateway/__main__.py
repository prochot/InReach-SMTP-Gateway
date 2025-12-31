# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Module entry point for the inReach SMTP Gateway."""

import asyncio

from .cli import main


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()) or 0)
