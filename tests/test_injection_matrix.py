"""Systematic hostile input, injection, whitespace, and dialect rejection tests."""
from __future__ import annotations

import unittest

from helpers import CronCageTestCase
from pycroncage import HIGH_FREQ_POLICY, CronCageError, parse_cron

POLICY = HIGH_FREQ_POLICY
SAFE = "0 0 * * *"


def _add_test(cls, name, function):
    setattr(cls, name, function)
    function.__name__ = name


class ControlCharacterMatrix(CronCageTestCase):
    pass


def _control_test(codepoint):
    def test(self):
        hostile = SAFE[:-1] + chr(codepoint)
        with self.assertRaises(CronCageError) as caught:
            parse_cron(hostile, policy=POLICY)
        self.assertIn(caught.exception.code, ("PYCRONCAGE_CONTROL_CHARACTER", "PYCRONCAGE_INVALID_UNICODE"))
    return test


for value in list(range(0x00, 0x09)) + list(range(0x0A, 0x20)) + [0x7F] + list(range(0x80, 0xA0)):
    _add_test(ControlCharacterMatrix, "test_control_%04x" % value, _control_test(value))


class UnicodeWhitespaceMatrix(CronCageTestCase):
    pass

UNICODE_WHITESPACE = (
    0x00A0,
    0x1680,
    0x2000,
    0x2001,
    0x2002,
    0x2003,
    0x2004,
    0x2005,
    0x2006,
    0x2007,
    0x2008,
    0x2009,
    0x200A,
    0x2028,
    0x2029,
    0x202F,
    0x205F,
    0x3000,
)


def _unicode_space_test(codepoint):
    def test(self):
        hostile = "0 0 " + chr(codepoint) + "* * *"
        with self.assertRaises(CronCageError) as caught:
            parse_cron(hostile, policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_UNICODE")
    return test


for space_value in UNICODE_WHITESPACE:
    _add_test(UnicodeWhitespaceMatrix, "test_unicode_space_%04x" % space_value, _unicode_space_test(space_value))


class BidiControlMatrix(CronCageTestCase):
    pass

BIDI_CONTROLS = (0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069)


def _bidi_test(codepoint):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 *" + chr(codepoint) + " * *", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_UNICODE")
    return test


for bidi_value in BIDI_CONTROLS:
    _add_test(BidiControlMatrix, "test_bidi_%04x" % bidi_value, _bidi_test(bidi_value))


class ShellInjectionMatrix(CronCageTestCase):
    pass

SHELL_FRAGMENTS = (
    "%",
    ";",
    "|",
    "`",
    "$",
    "&",
    "<",
    ">",
    "\\",
    "$(x)",
    "`id`",
    ";id",
    "|sh",
    "&&",
    "||",
    "'",
    '"',
    "(",
    ")",
    "{",
    "}",
    "[",
    "]",
    "~",
    "^",
)


def _shell_test(fragment):
    def test(self):
        hostile = "0 0 * * *" + fragment
        with self.assertRaises(CronCageError) as caught:
            parse_cron(hostile, policy=POLICY)
        self.assertIn(caught.exception.code, ("PYCRONCAGE_COMMAND_INJECTION", "PYCRONCAGE_INVALID_CHARACTER"))
    return test


for shell_index, shell_fragment in enumerate(SHELL_FRAGMENTS):
    _add_test(ShellInjectionMatrix, "test_shell_fragment_%02d" % shell_index, _shell_test(shell_fragment))


class EnvironmentInjectionMatrix(CronCageTestCase):
    pass

ENVIRONMENT_LINES = (
    "MAILTO=ops",
    "SHELL=/bin/sh",
    "PATH=/bin",
    "HOME=/",
    "USER=root",
    "LOGNAME=root",
    "PWD=/",
    "CRON_TZ=UTC",
    "LD_PRELOAD=/tmp/x",
    "BASH_ENV=/tmp/x",
    "ENV=/tmp/x",
    "PYTHONPATH=/tmp/x",
)


def _environment_test(prefix):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(prefix + " " + SAFE, policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_ENVIRONMENT_INJECTION")
    return test


for env_index, env_line in enumerate(ENVIRONMENT_LINES):
    _add_test(EnvironmentInjectionMatrix, "test_environment_%02d" % env_index, _environment_test(env_line))


class TrailingCommandMatrix(CronCageTestCase):
    pass

TRAILING_COMMANDS = (
    SAFE + " echo hi",
    SAFE + " /bin/sh",
    SAFE + " root echo hi",
    SAFE + " 2>&1",
    SAFE + " now",
    SAFE + " # comment",
    SAFE + " extra extra",
    SAFE + " touch tmp",
    SAFE + " true false",
    SAFE + " 2027",
    SAFE + " 0 0",
    SAFE + " x y z",
)


def _trailing_test(text):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(text, policy=POLICY)
        self.assertTrue(caught.exception.code.startswith("PYCRONCAGE_"))
    return test


for trailing_index, trailing_text in enumerate(TRAILING_COMMANDS):
    _add_test(TrailingCommandMatrix, "test_trailing_%02d" % trailing_index, _trailing_test(trailing_text))


class MacroRejectionMatrix(CronCageTestCase):
    pass

BAD_MACROS = (
    "@reboot",
    "@startup",
    "@every",
    "@hour",
    "@week",
    "@day",
    "@month",
    "@year",
    "@minutely",
    "@secondly",
    "@",
    "@YEARLYX",
    "@rebootx",
    "@unknown",
)


def _macro_reject_test(macro):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(macro, policy=POLICY)
        self.assertIn(caught.exception.code, ("PYCRONCAGE_INVALID_MACRO", "PYCRONCAGE_REBOOT_FORBIDDEN"))
    return test


for macro_index, macro_text in enumerate(BAD_MACROS):
    _add_test(MacroRejectionMatrix, "test_bad_macro_%02d" % macro_index, _macro_reject_test(macro_text))


class ShapeAndLengthTests(CronCageTestCase):
    pass

LEADING_TRAILING = (" " + SAFE, SAFE + " ", "  " + SAFE, SAFE + "  ", " " + SAFE + " ")


def _edge_space_test(text):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(text, policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_INPUT")
    return test


for edge_index, edge_text in enumerate(LEADING_TRAILING):
    _add_test(ShapeAndLengthTests, "test_edge_space_%02d" % edge_index, _edge_space_test(edge_text))

UNICODE_WORDS = ("０", "é", "零", "ＪＡＮ", "μ")


def _unicode_word_test(word):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 1 " + word + " 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_CHARACTER")
    return test


for unicode_index, unicode_word in enumerate(UNICODE_WORDS):
    _add_test(ShapeAndLengthTests, "test_unicode_word_%02d" % unicode_index, _unicode_word_test(unicode_word))


def _field_count_test(count):
    def test(self):
        text = " ".join(["0"] * count)
        with self.assertRaises(CronCageError) as caught:
            parse_cron(text, policy=POLICY)
        self.assertIn(caught.exception.code, ("PYCRONCAGE_FIELD_COUNT", "PYCRONCAGE_INVALID_VALUE", "PYCRONCAGE_TRAILING_COMMAND", "PYCRONCAGE_EMPTY_FIELD"))
    return test


for bad_count in (0, 1, 2, 3, 4):
    _add_test(ShapeAndLengthTests, "test_bad_field_count_%d" % bad_count, _field_count_test(bad_count))


class ExplicitInjectionTests(CronCageTestCase):
    def test_newline_crontab_injection(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 * * *\n1 1 * * *", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_CONTROL_CHARACTER")

    def test_carriage_return_crontab_injection(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 * * *\r1 1 * * *", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_CONTROL_CHARACTER")

    def test_percent_crontab_newline_semantics(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 * * *%", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_COMMAND_INJECTION")

    def test_command_substitution(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 * * *$(id)", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_COMMAND_INJECTION")

    def test_expression_too_long(self):
        policy = POLICY.replace(max_expression_length=64, max_field_length=32)
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0" * 65, policy=policy)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_EXPRESSION_TOO_LONG")

    def test_field_too_long(self):
        policy = POLICY.replace(max_field_length=8)
        with self.assertRaises(CronCageError) as caught:
            parse_cron("123456789 0 1 1 0", policy=policy)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_FIELD_TOO_LONG")

    def test_list_too_long(self):
        policy = POLICY.replace(max_list_items=4)
        with self.assertRaises(CronCageError) as caught:
            parse_cron("1,2,3,4,5 0 1 1 0", policy=policy)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_LIST_TOO_LONG")

    def test_empty_list_item(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("1,,2 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_EMPTY_FIELD")

    def test_wildcard_duplicate_list_flood(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("*,0 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_DUPLICATE_LIST_ITEM")
