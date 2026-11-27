"""Compute deterministic leap-aware next runs in UTC."""
from __future__ import annotations

from datetime import datetime, timezone

from pycroncage import HIGH_FREQ_POLICY, next_runs

start = datetime(2027, 1, 1, tzinfo=timezone.utc)
for run in next_runs("0 0 29 2 *", count=3, start=start, policy=HIGH_FREQ_POLICY):
    print(run.isoformat())
