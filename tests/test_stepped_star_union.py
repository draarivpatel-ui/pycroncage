"""Regression tests: stepped star fields follow cron unrestricted-star union semantics.

In Vixie cron and cronie a dom or dow field whose first character is '*' counts
as unrestricted for the day of month / day of week rule even when a step makes
it match fewer days, so the day match becomes AND instead of OR. Before the fix
pycroncage treated '*/2' as restricted and applied the union rule.
"""
from __future__ import annotations

import unittest
from datetime import datetime, timezone

from helpers import CronCageTestCase
from pycroncage import HIGH_FREQ_POLICY, next_runs, normalize_cron, parse_cron

POLICY = HIGH_FREQ_POLICY
UTC = timezone.utc


def _runs(expression, count=4, start=None):
    start = start or datetime(2026, 1, 1, tzinfo=UTC)
    return [item.strftime("%Y-%m-%d %H:%M") for item in next_runs(expression, count, start, policy=POLICY)]


class SteppedStarUnionTests(CronCageTestCase):
    def test_stepped_dom_and_restricted_dow_uses_intersection(self):
        # Mondays in early 2026: Jan 5 (odd), 12 (even), 19 (odd), 26 (even).
        self.assertEqual(
            _runs("0 12 */2 * 1", 3),
            ["2026-01-05 12:00", "2026-01-19 12:00", "2026-02-09 12:00"],
        )

    def test_stepped_dom_and_full_dow_range_matches_dom_only(self):
        self.assertEqual(
            _runs("0 12 */3 * 0-6", 4),
            ["2026-01-01 12:00", "2026-01-04 12:00", "2026-01-07 12:00", "2026-01-10 12:00"],
        )

    def test_stepped_dow_and_restricted_dom_uses_intersection(self):
        # dom 1 or 2 with even dow (Sun,Tue,Thu,Sat): Jan 1 2026 is a Thursday (fires),
        # Feb 1 and Mar 1 2026 are Sundays (fire); Feb 2 is a Monday (no).
        runs = _runs("0 12 1,2 * */2", 3)
        self.assertEqual(runs, ["2026-01-01 12:00", "2026-02-01 12:00", "2026-03-01 12:00"])

    def test_plain_union_still_applies_for_two_restricted_fields(self):
        # The classic Vixie union: restricted dom and restricted dow use OR.
        runs = _runs("30 4 1,15 * 5", 4)
        self.assertEqual(
            runs,
            ["2026-01-01 04:30", "2026-01-02 04:30", "2026-01-09 04:30", "2026-01-15 04:30"],
        )

    def test_normalization_preserves_stepped_star_semantics(self):
        normalized = normalize_cron("0 12 */2 * 1", policy=POLICY)
        self.assertIn("*/2", normalized)
        original = _runs("0 12 */2 * 1", 5)
        canon = _runs(normalized, 5)
        self.assertEqual(original, canon)

    def test_normalization_preserves_mixed_star_list(self):
        normalized = normalize_cron("0 12 */2,16 * 1", policy=POLICY)
        original = _runs("0 12 */2,16 * 1", 5)
        canon = _runs(normalized, 5)
        self.assertEqual(original, canon)
        reparsed = parse_cron(normalized, policy=POLICY)
        self.assertEqual(reparsed.normalized, normalized)

    def test_star_canonical_round_trips_through_parse(self):
        for expression in ("0 12 */2 * 1", "0 12 */3 * *", "0 12 * * */2"):
            normalized = normalize_cron(expression, policy=POLICY)
            self.assertEqual(_runs(expression, 4), _runs(normalized, 4), expression)


if __name__ == "__main__":
    unittest.main()
