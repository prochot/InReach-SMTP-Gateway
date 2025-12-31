# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Alex Prochot

"""Unittest entry point for the test suite."""

import sys
import unittest


def main():
    loader = unittest.TestLoader()
    suite = loader.discover("tests", pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
