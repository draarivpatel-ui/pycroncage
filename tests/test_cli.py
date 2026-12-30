"""Command line exit code, stdin, JSON, and terminal neutralization tests."""
from __future__ import annotations

import contextlib
import io
import json
import unittest

from helpers import CronCageTestCase, run_cli
from pycroncage.cli import main


class CliBasicTests(CronCageTestCase):
    def test_version(self):
        proc = run_cli("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"pycroncage 1.2.2\n")
        self.assertEqual(proc.stderr, b"")

    def test_no_command_usage_error(self):
        proc = run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"usage", proc.stderr.lower())

    def test_unknown_command_usage_error(self):
        proc = run_cli("bogus")
        self.assertEqual(proc.returncode, 2)

    def test_unknown_policy_usage_error(self):
        proc = run_cli("normalize", "0 0 * * *", "--policy", "bogus")
        self.assertEqual(proc.returncode, 2)

    def test_high_freq_alias(self):
        proc = run_cli("normalize", "0 0 * * 7", "--policy", "high-freq")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"0 0 * * 0\n")

    def test_normalize_success(self):
        proc = run_cli("normalize", "0 0 * * SUN", "--policy", "high_freq")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"0 0 * * 0\n")

    def test_normalize_json(self):
        proc = run_cli("normalize", "0 0 * * 7", "--policy", "high_freq", "--json")
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout.decode("ascii"))
        self.assertEqual(payload["normalized"], "0 0 * * 0")

    def test_normalize_invalid_exit_one(self):
        proc = run_cli("normalize", "0 0 * * *%", "--policy", "high_freq")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(b"PYCRONCAGE_COMMAND_INJECTION", proc.stderr)

    def test_stdin_single_trailing_newline_removed(self):
        proc = run_cli("normalize", "--policy", "high_freq", input_data=b"0 0 * * 7\n")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"0 0 * * 0\n")

    def test_stdin_two_trailing_newlines_rejected(self):
        proc = run_cli("normalize", "--policy", "high_freq", input_data=b"0 0 * * 7\n\n")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(b"PYCRONCAGE_CONTROL_CHARACTER", proc.stderr)

    def test_stdin_trailing_spaces_not_stripped(self):
        proc = run_cli("normalize", "--policy", "high_freq", input_data=b"0 0 * * 7  \n")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(b"PYCRONCAGE_INVALID_INPUT", proc.stderr)

    def test_stdin_invalid_utf8(self):
        proc = run_cli("normalize", "--policy", "high_freq", input_data=b"0 0 * * \xff")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"PYCRONCAGE_INVALID_UTF8", proc.stderr)

    def test_stdin_bounded(self):
        proc = run_cli("normalize", "--policy", "high_freq", input_data=b"0" * 300)
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"PYCRONCAGE_EXPRESSION_TOO_LONG", proc.stderr)

    def test_empty_stdin(self):
        proc = run_cli("normalize", "--policy", "high_freq", input_data=b"")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"PYCRONCAGE_EMPTY_FIELD", proc.stderr)


class CalledFromAProgramTests(unittest.TestCase):
    def test_main_with_arguments_leaves_the_streams_of_the_caller_alone(self):
        raw = io.BytesIO()
        with contextlib.redirect_stdout(io.TextIOWrapper(raw, encoding="utf-8", newline="\r\n")) as out:
            main(["normalize", "0 0 * * *"])
            print("mine")
            out.flush()
        self.assertTrue(raw.getvalue().endswith(b"mine\r\n"))


class CliCommandTests(CronCageTestCase):
    def test_audit_safe_exit_zero(self):
        proc = run_cli("audit", "15 9 * * 1", "--policy", "high_freq", "--from", "2027-01-01T00:00:00Z")
        self.assertEqual(proc.returncode, 0)
        self.assertIn(b"valid: yes", proc.stdout)

    def test_audit_runaway_exit_one(self):
        proc = run_cli("audit", "* * * * *", "--policy", "strict", "--from", "2027-01-01T00:00:00Z")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(b"valid: no", proc.stdout)
        self.assertIn(b"PYCRONCAGE_FREQUENCY_TOO_HIGH", proc.stdout)

    def test_audit_json_shape(self):
        proc = run_cli("audit", "*/15 * * * *", "--policy", "strict", "--from", "2027-01-01T00:00:00Z", "--json")
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout.decode("ascii"))
        self.assertTrue(payload["valid"])
        self.assertEqual(payload["frequency"]["min_interval_seconds"], 900)
        self.assertEqual(len(payload["next_runs"]), 3)

    def test_audit_injection_json_has_error(self):
        proc = run_cli("audit", "0 0 * * *%", "--policy", "high_freq", "--json")
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout.decode("ascii"))
        self.assertFalse(payload["valid"])
        self.assertEqual(payload["findings"][0]["code"], "PYCRONCAGE_COMMAND_INJECTION")

    def test_audit_invalid_timezone_exit_one(self):
        proc = run_cli("audit", "0 0 * * *", "--policy", "high_freq", "--timezone", "bad name", "--from", "2027-01-01T00:00:00Z")
        self.assertEqual(proc.returncode, 1)

    def test_next_json_leap(self):
        proc = run_cli("next", "0 0 29 2 *", "--policy", "high_freq", "--count", "2", "--from", "2027-01-01T00:00:00Z", "--json")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout.decode("ascii")), ["2028-02-29T00:00:00Z", "2032-02-29T00:00:00Z"])

    def test_next_plain_lines(self):
        proc = run_cli("next", "0 0 * * *", "--policy", "high_freq", "--count", "2", "--from", "2027-01-01T00:00:00Z")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"2027-01-02T00:00:00Z\n2027-01-03T00:00:00Z\n")

    def test_next_impossible_exit_one(self):
        proc = run_cli("next", "0 0 31 2 *", "--policy", "high_freq", "--from", "2027-01-01T00:00:00Z", "--horizon-days", "40")
        self.assertEqual(proc.returncode, 1)
        self.assertIn(b"PYCRONCAGE_NO_RUN_IN_HORIZON", proc.stderr)

    def test_next_invalid_count_exit_two(self):
        proc = run_cli("next", "0 0 * * *", "--policy", "high_freq", "--count", "0", "--from", "2027-01-01T00:00:00Z")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"PYCRONCAGE_INVALID_COUNT", proc.stderr)

    def test_next_invalid_start_exit_two(self):
        proc = run_cli("next", "0 0 * * *", "--policy", "high_freq", "--from", "not-a-date")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"PYCRONCAGE_INVALID_START", proc.stderr)

    def test_next_start_utc_overflow_is_typed_not_traceback(self):
        proc = run_cli("next", "0 0 * * *", "--policy", "high_freq", "--from", "9999-12-31T23:00:00-14:00")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"PYCRONCAGE_INVALID_START", proc.stderr)
        self.assertNotIn(b"Traceback", proc.stderr)

    def test_jitter_plain(self):
        proc = run_cli("jitter", "0 * * * *", "--policy", "high_freq", "--seed", "tenant-alpha")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"39 * * * *\n")

    def test_jitter_json(self):
        proc = run_cli("jitter", "0 * * * *", "--policy", "high_freq", "--seed", "tenant-alpha", "--json")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout.decode("ascii"))["jittered"], "39 * * * *")

    def test_jitter_invalid_seed(self):
        proc = run_cli("jitter", "0 * * * *", "--policy", "high_freq", "--seed", "")
        self.assertEqual(proc.returncode, 1)

    def test_control_input_does_not_emit_escape(self):
        proc = run_cli("normalize", "0 0 * * *\x1b[31m", "--policy", "high_freq")
        self.assertNotIn(b"\x1b", proc.stdout)
        self.assertNotIn(b"\x1b", proc.stderr)

    def test_json_output_ascii_only(self):
        proc = run_cli("audit", "0 0 * * *", "--policy", "high_freq", "--from", "2027-01-01T00:00:00Z", "--json")
        self.assertEqual(proc.returncode, 0)
        proc.stdout.decode("ascii")


class CliAdditionalSafetyTests(CronCageTestCase):
    def test_argparse_invalid_choice_is_neutralized(self):
        proc = run_cli("bogus\x1b[31m")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn(b"\x1b", proc.stderr)
        self.assertIn(b"\\x1b", proc.stderr)
