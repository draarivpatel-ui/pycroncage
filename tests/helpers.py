"""Shared deterministic unittest helpers."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class CronCageTestCase(unittest.TestCase):
    def assertErrorCode(self, error, code):
        self.assertEqual(error.code, code)
        self.assertTrue(error.code.startswith("PYCRONCAGE_"))
        self.assertIsInstance(error.detail, str)


def cli_env():
    env = os.environ.copy()
    env["PYTHONPATH"] = os.path.join(ROOT, "src")
    return env


def run_cli(*args, input_data=b"", timeout=15):
    command = [sys.executable, "-m", "pycroncage"] + list(args)
    return subprocess.run(
        command,
        input=input_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=cli_env(),
        cwd=ROOT,
        timeout=timeout,
    )
