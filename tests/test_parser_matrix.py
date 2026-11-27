"""Systematic boundary tests for the linear cron parser."""
from __future__ import annotations

import unittest

from helpers import CronCageTestCase
from pycroncage import HIGH_FREQ_POLICY, CronCageError, normalize_cron, parse_cron

POLICY = HIGH_FREQ_POLICY


def _add_test(cls, name, function):
    setattr(cls, name, function)
    function.__name__ = name


class MinuteValueMatrix(CronCageTestCase):
    pass


def _valid_minute(value):
    def test(self):
        parsed = parse_cron(str(value) + " 0 1 1 0", policy=POLICY)
        self.assertEqual(parsed.minutes, (value,))
        self.assertEqual(parsed.seconds, (0,))
    return test


def _invalid_minute(value):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(str(value) + " 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_VALUE")
    return test


for number in range(60):
    _add_test(MinuteValueMatrix, "test_minute_valid_%02d" % number, _valid_minute(number))
for number in range(60, 80):
    _add_test(MinuteValueMatrix, "test_minute_invalid_%02d" % number, _invalid_minute(number))


class HourValueMatrix(CronCageTestCase):
    pass


def _valid_hour(value):
    def test(self):
        parsed = parse_cron("0 " + str(value) + " 1 1 0", policy=POLICY)
        self.assertEqual(parsed.hours, (value,))
    return test


def _invalid_hour(value):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 " + str(value) + " 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_VALUE")
    return test


for number in range(24):
    _add_test(HourValueMatrix, "test_hour_valid_%02d" % number, _valid_hour(number))
for number in range(24, 34):
    _add_test(HourValueMatrix, "test_hour_invalid_%02d" % number, _invalid_hour(number))


class DayOfMonthValueMatrix(CronCageTestCase):
    pass


def _valid_dom(value):
    def test(self):
        parsed = parse_cron("0 0 " + str(value) + " 1 0", policy=POLICY)
        self.assertEqual(parsed.dom_values, (value,))
        self.assertFalse(parsed.dom_any)
    return test


def _invalid_dom(value):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 " + str(value) + " 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_VALUE")
    return test


for number in range(1, 32):
    _add_test(DayOfMonthValueMatrix, "test_dom_valid_%02d" % number, _valid_dom(number))
for number in (0,) + tuple(range(32, 41)):
    _add_test(DayOfMonthValueMatrix, "test_dom_invalid_%02d" % number, _invalid_dom(number))


class MonthValueMatrix(CronCageTestCase):
    pass


def _valid_month(value):
    def test(self):
        parsed = parse_cron("0 0 1 " + str(value) + " 0", policy=POLICY)
        self.assertEqual(parsed.months, (value,))
    return test


def _invalid_month(value):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 1 " + str(value) + " 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_VALUE")
    return test


for number in range(1, 13):
    _add_test(MonthValueMatrix, "test_month_valid_%02d" % number, _valid_month(number))
for number in (0,) + tuple(range(13, 21)):
    _add_test(MonthValueMatrix, "test_month_invalid_%02d" % number, _invalid_month(number))

MONTH_NAMES = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def _valid_month_name(index, name):
    def test(self):
        parsed = parse_cron("0 0 1 " + name + " 0", policy=POLICY)
        self.assertEqual(parsed.months, (index + 1,))
        lowered = parse_cron("0 0 1 " + name.lower() + " 0", policy=POLICY)
        self.assertEqual(lowered.months, (index + 1,))
    return test


for month_index, month_name in enumerate(MONTH_NAMES):
    _add_test(MonthValueMatrix, "test_month_name_%s" % month_name, _valid_month_name(month_index, month_name))


class DayOfWeekValueMatrix(CronCageTestCase):
    pass


def _valid_dow(value):
    def test(self):
        parsed = parse_cron("0 0 1 1 " + str(value), policy=POLICY)
        self.assertEqual(parsed.dow_values, (0 if value == 7 else value,))
        if value == 7:
            self.assertEqual(parsed.normalized.split(" ")[-1], "0")
    return test


def _invalid_dow(value):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 1 1 " + str(value), policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_VALUE")
    return test


for number in range(8):
    _add_test(DayOfWeekValueMatrix, "test_dow_valid_%d" % number, _valid_dow(number))
for number in range(8, 13):
    _add_test(DayOfWeekValueMatrix, "test_dow_invalid_%d" % number, _invalid_dow(number))

DOW_NAMES = ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")


def _valid_dow_name(index, name):
    def test(self):
        parsed = parse_cron("0 0 1 1 " + name, policy=POLICY)
        self.assertEqual(parsed.dow_values, (index,))
        mixed = parse_cron("0 0 1 1 " + name.lower(), policy=POLICY)
        self.assertEqual(mixed.dow_values, (index,))
    return test


for dow_index, dow_name in enumerate(DOW_NAMES):
    _add_test(DayOfWeekValueMatrix, "test_dow_name_%s" % dow_name, _valid_dow_name(dow_index, dow_name))


class SecondValueMatrix(CronCageTestCase):
    pass


def _valid_second(value):
    def test(self):
        parsed = parse_cron(str(value) + " 0 0 1 1 0", policy=POLICY)
        self.assertTrue(parsed.has_seconds)
        self.assertEqual(parsed.field_count, 6)
        self.assertEqual(parsed.seconds, (value,))
    return test


def _invalid_second(value):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(str(value) + " 0 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_VALUE")
    return test


for number in range(60):
    _add_test(SecondValueMatrix, "test_second_valid_%02d" % number, _valid_second(number))
for number in range(60, 70):
    _add_test(SecondValueMatrix, "test_second_invalid_%02d" % number, _invalid_second(number))


class StepMatrix(CronCageTestCase):
    pass


def _valid_step(step):
    def test(self):
        parsed = parse_cron("*/" + str(step) + " 0 1 1 0", policy=POLICY)
        self.assertEqual(parsed.minutes, tuple(range(0, 60, step)))
    return test


def _invalid_step(step):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("*/" + str(step) + " 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_STEP")
    return test


for number in range(1, 61):
    _add_test(StepMatrix, "test_minute_step_valid_%02d" % number, _valid_step(number))
for number in (0,) + tuple(range(61, 71)):
    _add_test(StepMatrix, "test_minute_step_invalid_%02d" % number, _invalid_step(number))


class RangeMatrix(CronCageTestCase):
    pass


def _valid_minute_range(start, end):
    def test(self):
        parsed = parse_cron(str(start) + "-" + str(end) + " 0 1 1 0", policy=POLICY)
        self.assertEqual(parsed.minutes, tuple(range(start, end + 1)))
    return test


for range_index, endpoints in enumerate(((0, 1), (0, 2), (0, 59), (1, 59), (10, 20), (20, 30), (30, 40), (40, 50), (50, 59), (5, 15), (15, 25), (25, 35), (35, 45), (45, 55), (2, 58), (3, 57), (4, 56), (6, 54), (7, 53), (8, 52), (9, 51), (11, 49), (12, 48), (13, 47), (14, 46), (16, 44), (17, 43), (18, 42), (19, 41), (21, 39))):
    _add_test(RangeMatrix, "test_minute_range_%02d" % range_index, _valid_minute_range(*endpoints))


def _reverse_range(start, end):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(str(start) + "-" + str(end) + " 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_RANGE")
    return test


for range_index, endpoints in enumerate(((1, 0), (2, 1), (59, 0), (50, 10), (30, 20), (40, 30), (55, 54), (20, 19), (11, 10), (9, 8))):
    _add_test(RangeMatrix, "test_reverse_range_%02d" % range_index, _reverse_range(*endpoints))


class DuplicateMatrix(CronCageTestCase):
    pass


def _duplicate_single(value):
    def test(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron(str(value) + "," + str(value) + " 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_DUPLICATE_LIST_ITEM")
    return test


for number in range(20):
    _add_test(DuplicateMatrix, "test_duplicate_single_%02d" % number, _duplicate_single(number))


def _overlap_range(value):
    def test(self):
        first = str(value) + "-" + str(value + 5)
        second = str(value + 3) + "-" + str(value + 8)
        with self.assertRaises(CronCageError) as caught:
            parse_cron(first + "," + second + " 0 1 1 0", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_DUPLICATE_LIST_ITEM")
    return test


for number in range(0, 40, 4):
    _add_test(DuplicateMatrix, "test_overlap_range_%02d" % number, _overlap_range(number))


class MacroMatrix(CronCageTestCase):
    pass

MACROS = {
    "@yearly": (0, 0, (1,), (1,), tuple(range(7))),
    "@annually": (0, 0, (1,), (1,), tuple(range(7))),
    "@monthly": (0, 0, (1,), tuple(range(1, 13)), tuple(range(7))),
    "@weekly": (0, 0, tuple(range(1, 32)), tuple(range(1, 13)), (0,)),
    "@daily": (0, 0, tuple(range(1, 32)), tuple(range(1, 13)), tuple(range(7))),
    "@midnight": (0, 0, tuple(range(1, 32)), tuple(range(1, 13)), tuple(range(7))),
    "@hourly": (0, tuple(range(24)), tuple(range(1, 32)), tuple(range(1, 13)), tuple(range(7))),
}


def _macro_test(name, expected):
    def test(self):
        parsed = parse_cron(name, policy=POLICY)
        minute, hour, dom, month, dow = expected
        self.assertEqual(parsed.macro, name)
        self.assertEqual(parsed.minutes, (minute,))
        self.assertEqual(parsed.hours, hour if isinstance(hour, tuple) else (hour,))
        self.assertEqual(parsed.dom_values, dom)
        self.assertEqual(parsed.months, month)
        self.assertEqual(parsed.dow_values, dow)
    return test


for macro_name, macro_expected in MACROS.items():
    _add_test(MacroMatrix, "test_macro_" + macro_name[1:], _macro_test(macro_name, macro_expected))


class CanonicalizationTests(CronCageTestCase):
    def test_normalize_weekday_seven(self):
        self.assertEqual(normalize_cron("0 0 * * 7", policy=POLICY), "0 0 * * 0")

    def test_normalize_names(self):
        self.assertEqual(normalize_cron("0 0 1 JAN MON", policy=POLICY), "0 0 1 1 1")

    def test_normalize_step_semantics(self):
        self.assertEqual(normalize_cron("*/15 * * * *", policy=POLICY), "0,15,30,45 * * * *")

    def test_multiple_internal_spaces(self):
        self.assertEqual(normalize_cron("0   0   *   *   *", policy=POLICY), "0 0 * * *")

    def test_ascii_tab_field_separators(self):
        self.assertEqual(normalize_cron("0\t0\t*\t*\t*", policy=POLICY), "0 0 * * *")

    def test_mixed_ascii_space_and_tab_separators(self):
        self.assertEqual(normalize_cron("0 \t0\t * \t*  \t*", policy=POLICY), "0 0 * * *")

    def test_leading_and_trailing_tabs_rejected(self):
        for text in ("\t0 0 * * *", "0 0 * * *\t"):
            with self.assertRaises(CronCageError) as caught:
                parse_cron(text, policy=POLICY)
            self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_INPUT")

    def test_leading_zero_numbers(self):
        self.assertEqual(normalize_cron("005 04 03 02 01", policy=POLICY), "5 4 3 2 1")

    def test_wraparound_requires_opt_in(self):
        with self.assertRaises(CronCageError):
            parse_cron("50-10 * * * *", policy=POLICY)
        parsed = parse_cron("50-10 * * * *", policy=POLICY.replace(allow_wraparound_ranges=True))
        self.assertIn(59, parsed.minutes)
        self.assertIn(0, parsed.minutes)
        self.assertIn(10, parsed.minutes)

    def test_fri_to_numeric_sunday_range(self):
        parsed = parse_cron("0 0 * * FRI-7", policy=POLICY)
        self.assertEqual(parsed.dow_values, (0, 5, 6))

    def test_zero_to_seven_dow_range_rejected_as_duplicate(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("0 0 * * 0-7", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_DUPLICATE_LIST_ITEM")

    def test_single_with_step_is_rejected_as_ambiguous(self):
        with self.assertRaises(CronCageError) as caught:
            parse_cron("5/10 * * * *", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_STEP")
