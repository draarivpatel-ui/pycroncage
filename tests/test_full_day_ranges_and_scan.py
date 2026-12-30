import time
import unittest
from datetime import datetime, timedelta, timezone

from pycroncage import CODE, CronCageError, CronPolicy, audit_cron, estimate_frequency, next_runs, parse_cron, schedule

START = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
WEEKLY = CronPolicy(min_interval_seconds=6 * 86400, max_runs_per_hour=0, max_runs_per_day=0)


class FullDayRangeTests(unittest.TestCase):
    def test_explicit_full_range_joins_the_day_union(self):
        for text in ("0 0 1-31 * 1", "0 0 1-15,16-31 * 1", "0 0 5 * 0-6", "0 0 5 * 1-7", "0 0 2-30/2,*/2 * 1"):
            days = [run.day for run in next_runs(text, count=4, start=START, policy="high_freq")]
            self.assertEqual(days, [2, 3, 4, 5], text)
            self.assertEqual(estimate_frequency(text, "high_freq").min_interval_seconds, 86400, text)
            self.assertFalse(audit_cron(text, policy=WEEKLY).valid, text)

    def test_canonical_form_keeps_the_meaning(self):
        for text, expected in (("0 0 1-31 * 1", "0 0 1-31 * 1"), ("0 0 5 * 1-7", "0 0 5 * 0-6"), ("0 0 1-31 * *", "0 0 * * *"),
                               ("0 0 * * 0-6", "0 0 * * *"), ("0 0 1-31 * 0-6", "0 0 * * *"), ("0 0 */1 * 1", "0 0 * * 1"), ("0 0 ? * 1", "0 0 * * 1")):
            parsed = parse_cron(text, policy="high_freq")
            self.assertEqual(parsed.normalized, expected, text)
            self.assertEqual(parse_cron(parsed.normalized, policy="high_freq").normalized, expected)

    def test_a_star_still_leaves_the_weekday_alone(self):
        self.assertTrue(audit_cron("0 0 * * 1", policy=WEEKLY).valid)

    def test_seconds_schedule_with_a_timezone_is_audited_quickly(self):
        policy = CronPolicy(allow_seconds=True, min_interval_seconds=2, max_runs_per_hour=0, max_runs_per_day=0)
        started = time.monotonic()
        result = audit_cron("*/2 * * * * *", policy=policy, timezone="America/New_York", start=datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(result.valid)
        self.assertLess(time.monotonic() - started, 20.0)

    def test_fast_transition_scan_matches_the_converted_instants(self):
        start = datetime(2027, 1, 1, 0, 0, 0, 5, tzinfo=timezone.utc)
        for name in ("America/New_York", "Australia/Lord_Howe", "Europe/London"):
            try:
                zone = schedule._load_timezone(name)
            except CronCageError as error:
                if error.code == CODE["TIMEZONE_UNAVAILABLE"]:
                    self.skipTest("IANA timezone data is unavailable")
                raise
            for text in ("0 */20 * * * *", "0 30 1-3 * * 0", "0 0 2 L * *"):
                expression = parse_cron(text, policy="high_freq")
                for transition in schedule._enumerate_transitions(zone, start, start + timedelta(days=700)):
                    slow = schedule._transition_window_events(expression, zone, transition, start)
                    fast = schedule._transition_offsets(expression, zone, transition, start)
                    whole = transition.replace(microsecond=0)
                    edge = timedelta(seconds=172800)
                    self.assertEqual([whole + timedelta(seconds=value) for value in fast if abs(value) < 172800],
                                     [event for event in slow if abs(event - whole) < edge], (name, text))


if __name__ == "__main__":
    unittest.main()
