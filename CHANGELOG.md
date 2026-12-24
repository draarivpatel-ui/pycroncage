# Changelog

## 1.1.1 - 2026-12-24

- Corrected the README installation instructions for the published package.
- Removed the production-grade label from the README introduction.

## 1.1.0

- A day field that lists every day without a leading `*`, such as `1-31`, stays restricted when the other day field is restricted too. `0 0 1-31 * 1` is reported as daily, as Vixie cron runs it.
- Seconds schedules with a time zone are audited much faster.

## 1.0.0

Initial production release.

- Strict zero-ReDoS parser and canonical normalizer for five-field cron, optional six-field seconds, macros, named months, and named weekdays.
- Injection and hostile whitespace rejection for untrusted cron input.
- Quartz modifier recognition behind explicit policy opt-in.
- Exact Gregorian-cycle frequency analysis and configurable frequency caps.
- Deterministic UTC next-run calculation with optional IANA timezone evaluation, DST advisories, and timezone-aware frequency enforcement.
- Vixie day-of-month plus day-of-week union handling with explicit ambiguity findings.
- Thundering-herd detection and deterministic jitter suggestions.
- Immutable typed policy, expression, finding, frequency, and audit result objects.
- Command line interface with `audit`, `next`, `normalize`, and `jitter` commands.
