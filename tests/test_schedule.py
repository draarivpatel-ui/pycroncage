"""Deterministic next-run, Gregorian frequency, union, timezone, and DST tests."""
from __future__ import annotations

import unittest
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from helpers import CronCageTestCase
from pycroncage import HIGH_FREQ_POLICY, SAAS_POLICY, CronCageError, audit_cron, day_matches, detect_dst_hazards, estimate_frequency, next_runs, parse_cron

from pycroncage.schedule import _DayRule, _fast_day_matches

POLICY = HIGH_FREQ_POLICY
UTC = timezone.utc


def _add_test(cls, name, function):
    setattr(cls, name, function)
    function.__name__ = name


class QuartzDayMatrix(CronCageTestCase):
    def test_calendar_analysis_matches_next_run_day_rules(self):
        # For example, 1W on a Saturday must move to Monday, not the previous month.
        dom = ["L", "LW"] + [f"{day}W" for day in range(1, 32)]
        dow = [f"{day}L" for day in range(7)]
        dow.extend(f"{day}#{nth}" for day in range(7) for nth in range(1, 6))
        schedules = [f"0 0 {modifier} * ?" for modifier in dom]
        schedules.extend(f"0 0 ? * {modifier}" for modifier in dow)
        for schedule in schedules:
            expression = parse_cron(schedule, policy=POLICY)
            rule = _DayRule(*(getattr(expression, field) for field in _DayRule._fields))
            for year in (2027, 2028, 2096, 2100):
                for month in range(1, 13):
                    first, days = monthrange(year, month)
                    first_cron_dow = (first + 1) % 7
                    for day in range(1, days + 1):
                        current = date(year, month, day)
                        self.assertEqual(
                            day_matches(expression, current),
                            _fast_day_matches(rule, days, day, first_cron_dow),
                            (schedule, current),
                        )


class DailyNextRunMatrix(CronCageTestCase):
    pass


def _daily_next_test(day):
    def test(self):
        start = datetime(2027, 1, day, tzinfo=UTC)
        runs = next_runs("0 0 * * *", 1, start, policy=POLICY)
        expected = datetime(2027, 1, day, tzinfo=UTC) + timedelta(days=1)
        self.assertEqual(runs, (expected,))
    return test


for day_number in range(1, 32):
    _add_test(DailyNextRunMatrix, "test_daily_next_january_%02d" % day_number, _daily_next_test(day_number))


class WeekdayNextRunMatrix(CronCageTestCase):
    pass

WEEKDAY_EXPECTED = {
    0: date(2027, 1, 10),
    1: date(2027, 1, 11),
    2: date(2027, 1, 5),
    3: date(2027, 1, 6),
    4: date(2027, 1, 7),
    5: date(2027, 1, 8),
    6: date(2027, 1, 9),
}


def _weekday_next_test(dow):
    def test(self):
        start = datetime(2027, 1, 4, 12, 0, tzinfo=UTC)
        runs = next_runs("0 0 * * " + str(dow), 1, start, policy=POLICY)
        expected_date = WEEKDAY_EXPECTED[dow]
        self.assertEqual(runs[0].date(), expected_date)
        self.assertEqual((runs[0].hour, runs[0].minute, runs[0].second), (0, 0, 0))
    return test


for dow_number in range(7):
    _add_test(WeekdayNextRunMatrix, "test_weekday_next_%d" % dow_number, _weekday_next_test(dow_number))


class MonthBoundaryMatrix(CronCageTestCase):
    pass

MONTH_FINAL_DAYS = ((1, 31), (2, 28), (3, 31), (4, 30), (5, 31), (6, 30), (7, 31), (8, 31), (9, 30), (10, 31), (11, 30), (12, 31))


def _month_boundary_test(month, final_day):
    def test(self):
        start = datetime(2027, month, final_day, 0, 0, tzinfo=UTC)
        runs = next_runs("0 0 1 * *", 1, start, policy=POLICY)
        if month == 12:
            expected = datetime(2028, 1, 1, tzinfo=UTC)
        else:
            expected = datetime(2027, month + 1, 1, tzinfo=UTC)
        self.assertEqual(runs, (expected,))
    return test


for month_number, final in MONTH_FINAL_DAYS:
    _add_test(MonthBoundaryMatrix, "test_month_boundary_%02d" % month_number, _month_boundary_test(month_number, final))


class FrequencyMatrix(CronCageTestCase):
    pass

FREQUENCY_CASES = (
    ("* * * * *", 60, 60, 1440, 1440),
    ("*/2 * * * *", 120, 30, 720, 720),
    ("*/5 * * * *", 300, 12, 288, 288),
    ("*/10 * * * *", 600, 6, 144, 144),
    ("*/15 * * * *", 900, 4, 96, 96),
    ("*/20 * * * *", 1200, 3, 72, 72),
    ("*/30 * * * *", 1800, 2, 48, 48),
    ("0 * * * *", 3600, 1, 24, 24),
    ("0 */2 * * *", 7200, 1, 12, 12),
    ("0 */4 * * *", 14400, 1, 6, 6),
    ("0 */6 * * *", 21600, 1, 4, 4),
    ("0 */12 * * *", 43200, 1, 2, 2),
    ("0 0 * * *", 86400, 1, 1, 1),
    ("0,30 * * * *", 1800, 2, 48, 48),
    ("0,15,30,45 * * * *", 900, 4, 96, 96),
    ("59,0 * * * *", 60, 2, 48, 48),
    ("0 0,12 * * *", 43200, 1, 2, 2),
    ("0 23,0 * * *", 3600, 1, 2, 2),
    ("* * * * * *", 1, 3600, 86400, 86400),
    ("*/10 * * * * *", 10, 360, 8640, 8640),
)


def _frequency_test(expression, minimum, hourly, daily, times):
    def test(self):
        frequency = estimate_frequency(expression, policy=POLICY)
        self.assertEqual(frequency.min_interval_seconds, minimum)
        self.assertEqual(frequency.max_runs_per_hour, hourly)
        self.assertEqual(frequency.max_runs_per_day, daily)
        self.assertEqual(frequency.times_per_day, times)
        self.assertTrue(frequency.reachable)
    return test


for frequency_index, frequency_case in enumerate(FREQUENCY_CASES):
    _add_test(FrequencyMatrix, "test_frequency_%02d" % frequency_index, _frequency_test(*frequency_case))


class CalendarCorrectnessTests(CronCageTestCase):
    def test_strictly_future_excludes_exact_start(self):
        start = datetime(2027, 1, 1, tzinfo=UTC)
        self.assertEqual(next_runs("0 0 * * *", 1, start, policy=POLICY), (datetime(2027, 1, 2, tzinfo=UTC),))

    def test_start_microsecond_excludes_same_second(self):
        start = datetime(2027, 1, 1, 0, 0, 0, 1, tzinfo=UTC)
        self.assertEqual(next_runs("0 0 * * *", 1, start, policy=POLICY), (datetime(2027, 1, 2, tzinfo=UTC),))

    def test_naive_start_is_utc(self):
        runs = next_runs("0 0 * * *", 1, datetime(2027, 1, 1), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 1, 2, tzinfo=UTC),))

    def test_leap_day_2028(self):
        runs = next_runs("0 0 29 2 *", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2028, 2, 29, tzinfo=UTC),))

    def test_leap_day_sequence(self):
        runs = next_runs("0 0 29 2 *", 3, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual([item.year for item in runs], [2028, 2032, 2036])

    def test_nonleap_2027_has_no_february_29_in_one_year(self):
        with self.assertRaises(CronCageError) as caught:
            next_runs("0 0 29 2 *", 1, datetime(2027, 3, 1, tzinfo=UTC), policy=POLICY, horizon_days=365)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_NO_RUN_IN_HORIZON")

    def test_february_30_impossible(self):
        frequency = estimate_frequency("0 0 30 2 *", policy=POLICY)
        self.assertFalse(frequency.reachable)
        self.assertEqual(frequency.valid_date_count, 0)

    def test_february_31_impossible(self):
        frequency = estimate_frequency("0 0 31 2 *", policy=POLICY)
        self.assertFalse(frequency.reachable)

    def test_april_31_impossible(self):
        frequency = estimate_frequency("0 0 31 4 *", policy=POLICY)
        self.assertFalse(frequency.reachable)

    def test_february_29_reachable(self):
        frequency = estimate_frequency("0 0 29 2 *", policy=POLICY)
        self.assertTrue(frequency.reachable)
        self.assertEqual(frequency.valid_date_count, 97)

    def test_impossible_audit_error(self):
        result = audit_cron("0 0 31 2 *", policy=POLICY, start=datetime(2027, 1, 1, tzinfo=UTC))
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_IMPOSSIBLE_DATE", [item.code for item in result.findings])

    def test_no_run_in_short_horizon_audit_error(self):
        result = audit_cron("0 0 29 2 *", policy=POLICY, start=datetime(2027, 3, 1, tzinfo=UTC), horizon_days=30)
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_NO_RUN_IN_HORIZON", [item.code for item in result.findings])

    def test_partial_results_inside_horizon(self):
        runs = next_runs("0 0 29 2 *", 3, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY, horizon_days=500)
        self.assertEqual(runs, (datetime(2028, 2, 29, tzinfo=UTC),))

    def test_month_end_last_day(self):
        runs = next_runs("0 0 31 1 *", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 1, 31, tzinfo=UTC),))

    def test_year_boundary(self):
        runs = next_runs("0 0 1 1 *", 1, datetime(2027, 12, 31, 23, 0, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2028, 1, 1, tzinfo=UTC),))

    def test_count_two_deterministic(self):
        start = datetime(2027, 1, 1, tzinfo=UTC)
        self.assertEqual(next_runs("0 0 * * *", 2, start, policy=POLICY), next_runs("0 0 * * *", 2, start, policy=POLICY))

    def test_invalid_count_zero(self):
        with self.assertRaises(CronCageError) as caught:
            next_runs("0 0 * * *", 0, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_COUNT")

    def test_invalid_count_over_policy(self):
        with self.assertRaises(CronCageError) as caught:
            next_runs("0 0 * * *", POLICY.max_next_runs + 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_COUNT")

    def test_invalid_start_type(self):
        with self.assertRaises(CronCageError) as caught:
            next_runs("0 0 * * *", 1, "2027-01-01", policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_START")

    def test_invalid_horizon_type(self):
        with self.assertRaises(CronCageError) as caught:
            next_runs("0 0 * * *", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY, horizon_days=0)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_INPUT")

    def test_final_representable_day_can_return_last_run(self):
        start = datetime(9999, 12, 30, 23, 59, 59, tzinfo=UTC)
        self.assertEqual(next_runs("0 0 * * *", 1, start, policy=POLICY), (datetime(9999, 12, 31, tzinfo=UTC),))

    def test_datetime_maximum_horizon_is_typed_not_overflow(self):
        with self.assertRaises(CronCageError) as caught:
            next_runs("0 0 * * *", 1, datetime(9999, 12, 31, tzinfo=UTC), policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_NO_RUN_IN_HORIZON")

    def test_start_offset_conversion_overflow_is_typed(self):
        aware = datetime(9999, 12, 31, 23, 0, tzinfo=timezone(timedelta(hours=-14)))
        with self.assertRaises(CronCageError) as caught:
            next_runs("0 0 * * *", 1, aware, policy=POLICY)
        self.assertErrorCode(caught.exception, "PYCRONCAGE_INVALID_START")


class DomDowUnionTests(CronCageTestCase):
    def test_union_matches_day_of_month_when_not_monday(self):
        parsed = parse_cron("0 0 15 * 1", policy=POLICY)
        self.assertTrue(day_matches(parsed, date(2027, 1, 15)))
        self.assertEqual(date(2027, 1, 15).weekday(), 4)

    def test_union_matches_monday_when_not_day_of_month(self):
        parsed = parse_cron("0 0 15 * 1", policy=POLICY)
        self.assertTrue(day_matches(parsed, date(2027, 1, 4)))
        self.assertEqual(date(2027, 1, 4).weekday(), 0)

    def test_union_rejects_neither(self):
        parsed = parse_cron("0 0 15 * 1", policy=POLICY)
        self.assertFalse(day_matches(parsed, date(2027, 1, 5)))

    def test_union_next_order(self):
        runs = next_runs("0 0 15 * 1", 2, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual([item.date() for item in runs], [date(2027, 1, 4), date(2027, 1, 11)])

    def test_union_audit_advisory(self):
        result = audit_cron("0 0 15 * 1", policy=POLICY, start=datetime(2027, 1, 1, tzinfo=UTC))
        self.assertIn("PYCRONCAGE_DOM_DOW_UNION", [item.code for item in result.findings])

    def test_unrestricted_dow_does_not_expand_dom(self):
        frequency = estimate_frequency("0 0 29 2 *", policy=POLICY)
        self.assertEqual(frequency.valid_date_count, 97)

    def test_unrestricted_dom_does_not_expand_weekly(self):
        frequency = estimate_frequency("0 0 * * 1", policy=POLICY)
        self.assertEqual(frequency.times_per_day, 1)
        self.assertEqual(frequency.min_interval_seconds, 604800)


class QuartzScheduleTests(CronCageTestCase):
    def test_last_day_january(self):
        runs = next_runs("0 0 L * ?", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 1, 31, tzinfo=UTC),))

    def test_last_day_february_nonleap(self):
        runs = next_runs("0 0 L 2 ?", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 2, 28, tzinfo=UTC),))

    def test_last_day_february_leap(self):
        runs = next_runs("0 0 L 2 ?", 1, datetime(2028, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2028, 2, 29, tzinfo=UTC),))

    def test_nearest_weekday_saturday(self):
        runs = next_runs("0 0 15W 5 ?", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 5, 14, tzinfo=UTC),))

    def test_nearest_weekday_sunday(self):
        runs = next_runs("0 0 15W 8 ?", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 8, 16, tzinfo=UTC),))

    def test_last_friday(self):
        runs = next_runs("0 0 ? 1 5L", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 1, 29, tzinfo=UTC),))

    def test_third_friday(self):
        runs = next_runs("0 0 ? 1 5#3", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertEqual(runs, (datetime(2027, 1, 15, tzinfo=UTC),))


class TimezoneTests(CronCageTestCase):
    def setUp(self):
        try:
            next_runs("0 0 * * *", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY, timezone="America/New_York")
        except CronCageError as error:
            if error.code == "PYCRONCAGE_TIMEZONE_UNAVAILABLE":
                self.skipTest("IANA timezone data unavailable")

    def test_timezone_utc_offset_winter(self):
        runs = next_runs("0 9 * * *", 1, datetime(2027, 1, 1, tzinfo=UTC), policy=POLICY, timezone="America/New_York")
        self.assertEqual(runs, (datetime(2027, 1, 1, 14, 0, tzinfo=UTC),))

    def test_timezone_utc_offset_summer(self):
        runs = next_runs("0 9 * * *", 1, datetime(2027, 7, 1, tzinfo=UTC), policy=POLICY, timezone="America/New_York")
        self.assertEqual(runs, (datetime(2027, 7, 1, 13, 0, tzinfo=UTC),))

    def test_spring_forward_nonexistent_time_skipped(self):
        runs = next_runs("30 2 * * *", 1, datetime(2026, 3, 7, 12, 0, tzinfo=UTC), policy=POLICY, timezone="America/New_York")
        self.assertEqual(runs, (datetime(2026, 3, 9, 6, 30, tzinfo=UTC),))

    def test_fall_back_repeated_time_returns_both(self):
        runs = next_runs("30 1 * * *", 2, datetime(2026, 10, 31, 12, 0, tzinfo=UTC), policy=POLICY, timezone="America/New_York")
        self.assertEqual(runs, (datetime(2026, 11, 1, 5, 30, tzinfo=UTC), datetime(2026, 11, 1, 6, 30, tzinfo=UTC)))

    def test_transition_timestamp_does_not_inherit_start_microseconds(self):
        start = datetime(2026, 3, 7, 12, microsecond=500000, tzinfo=UTC)
        hazards = detect_dst_hazards("30 2 * * *", "America/New_York", start, days=2, policy=POLICY)
        self.assertEqual([item.transition_utc for item in hazards], ["2026-03-08T07:00:00+00:00"])

    def test_dst_nonexistent_advisory(self):
        hazards = detect_dst_hazards("30 2 * * *", "America/New_York", datetime(2026, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertIn("PYCRONCAGE_DST_NONEXISTENT", [item.code for item in hazards])

    def test_dst_ambiguous_advisory(self):
        hazards = detect_dst_hazards("30 1 * * *", "America/New_York", datetime(2026, 1, 1, tzinfo=UTC), policy=POLICY)
        self.assertIn("PYCRONCAGE_DST_AMBIGUOUS", [item.code for item in hazards])

    def test_audit_includes_dst_advisory(self):
        result = audit_cron("30 2 * * *", policy=POLICY, timezone="America/New_York", start=datetime(2026, 1, 1, tzinfo=UTC))
        self.assertIn("PYCRONCAGE_DST_NONEXISTENT", [item.code for item in result.findings])

    def test_invalid_timezone_name(self):
        result = audit_cron("0 0 * * *", policy=POLICY, timezone="bad name", start=datetime(2027, 1, 1, tzinfo=UTC))
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_INVALID_TIMEZONE", [item.code for item in result.findings])

    def test_invalid_timezone_punctuation_is_rejected(self):
        for name in ("bad;name", "bad\\name", "C:\\tzif", "America/./New_York"):
            result = audit_cron("0 0 * * *", policy=POLICY, timezone=name, start=datetime(2027, 1, 1, tzinfo=UTC))
            self.assertFalse(result.valid, name)
            self.assertIn("PYCRONCAGE_INVALID_TIMEZONE", [item.code for item in result.findings])

    def test_dst_transition_compression_is_frequency_error(self):
        result = audit_cron(
            "0,59 1,3 8 3 *",
            policy=SAAS_POLICY,
            timezone="America/New_York",
            start=datetime(2026, 3, 7, 12, 0, tzinfo=UTC),
        )
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_FREQUENCY_TOO_HIGH", [item.code for item in result.findings])

    def test_dst_transition_compression_caught_by_transition_scan(self):
        policy = HIGH_FREQ_POLICY.replace(min_interval_seconds=59)
        result = audit_cron(
            "0,59 0,59 1,3 8 3 *",
            policy=policy,
            timezone="America/New_York",
            start=datetime(2026, 3, 7, 12, 0, tzinfo=UTC),
        )
        self.assertFalse(result.valid)
        self.assertIn("PYCRONCAGE_FREQUENCY_TOO_HIGH", [item.code for item in result.findings])

    def test_dst_frequency_check_not_suppressed_by_sample_horizon(self):
        result = audit_cron(
            "0,59 1,3 8 3 *",
            policy=SAAS_POLICY,
            timezone="America/New_York",
            start=datetime(2026, 3, 7, 12, 0, tzinfo=UTC),
            horizon_days=1,
        )
        self.assertIn("PYCRONCAGE_FREQUENCY_TOO_HIGH", [item.code for item in result.findings])

    def test_far_future_timezone_horizon_is_bounded(self):
        hazards = detect_dst_hazards("0 0 * * *", "America/New_York", datetime(9999, 12, 31, tzinfo=UTC), policy=POLICY)
        self.assertIsInstance(hazards, tuple)
