"""Audit representative SaaS tenant schedules."""
from __future__ import annotations

from datetime import datetime, timezone

from pycroncage import SAAS_POLICY, audit_cron

expressions = (
    "*/10 * * * *",
    "0 9 * * 1-5",
    "* * * * *",
    "0 0 31 2 *",
)

start = datetime(2027, 1, 1, tzinfo=timezone.utc)
for expression in expressions:
    result = audit_cron(expression, policy=SAAS_POLICY, start=start)
    print(expression)
    print("  valid:", result.valid)
    for finding in result.findings:
        print(" ", finding.severity, finding.code)
