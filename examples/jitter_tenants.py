"""Spread top-of-hour tenant schedules with deterministic jitter."""
from __future__ import annotations

from pycroncage import HIGH_FREQ_POLICY, suggest_jittered_cron

for tenant in ("tenant-alpha", "tenant-beta", "tenant-gamma"):
    print(tenant, suggest_jittered_cron("0 * * * *", tenant, policy=HIGH_FREQ_POLICY))
