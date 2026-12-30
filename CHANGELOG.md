# Changelog

## 1.2.2 - 2026-12-30

- CLI output uses LF line endings on Windows as it does on other systems, so machine-readable output is byte-for-byte consistent.
- The fields of the result objects have types, so `mypy --strict` can check code that reads `result.valid`. Before, every field was `Any`.

## 1.2.1 - 2026-12-29

- A change to or from daylight saving time is reported at its exact second. When the scan started with a fraction of a second, that fraction was added to the time of the change.

## 1.2.0 - 2026-12-24

- Stepped day fields such as `*/2` now follow cron unrestricted-star semantics for the day of month and day of week rule: because the field starts with a star it is unrestricted, so the day match is an intersection and not a union. Before this change `0 0 */2 * 1` was evaluated as firing on every odd-numbered day and every Monday, while cron only fires on Mondays that fall on odd-numbered days. Canonical forms now keep the stepped star shape so normalization round trips keep the same meaning.
- For the Quartz sign `?`, `dom_values` and `dow_values` now hold every day, as they do for `*`. They were empty before.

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
