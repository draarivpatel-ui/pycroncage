# pycroncage

`pycroncage` is a production-grade, zero-dependency Python cron expression security firewall, frequency limiter, and deterministic next-run validator. It is designed for multi-tenant SaaS schedulers, Celery, Airflow, APScheduler, webhook driven schedules, AI agent recurring tasks, and CI systems that accept cron syntax from less trusted callers.

The library defends against runaway job storms and frequency denial of service (CWE-400), crontab line and command injection (CWE-78 and CWE-93), impossible dates that can make naive schedulers loop forever, and dialect confusion among five-field Vixie cron, six-field cron with seconds, Quartz modifiers, and `@reboot`.

Python 3.9 through 3.13 are supported. There are no runtime dependencies.

## What it rejects or flags

- Shell and crontab command injection, including newlines, carriage returns, percent signs, command separators, pipes, backticks, command substitution, redirection, environment assignments such as `MAILTO=`, and trailing shell commands.
- Unicode and terminal ambiguity, including C0 controls other than ASCII tab field separators, C1 controls, bidirectional controls, Unicode whitespace, unpaired surrogates, and leading or trailing whitespace.
- Runaway frequencies such as `* * * * *` or burst-list evasion such as `0,1,2,3,4,5 * * * *` when they violate the selected policy.
- Duplicate and overlapping list items, excessive lists, zero or out-of-range steps, reverse ranges, overlong fields, and overlong expressions.
- Impossible schedules such as `0 0 31 2 *` and schedules with no fire time in a caller supplied bounded horizon.
- Six-field seconds expressions unless the policy explicitly enables them.
- Quartz `?`, `L`, `W`, and `#` modifiers unless the policy explicitly enables them.
- `@reboot` unless the policy explicitly enables it. It remains event driven and has no periodic next run.
- Ambiguous restricted day-of-month plus day-of-week combinations. pycroncage evaluates the standard Vixie union rule and emits an explicit advisory.
- Top-of-hour and midnight thundering-herd schedules, with deterministic jitter suggestions that validate the input and never return a policy violating or higher-frequency schedule.
- Timezone schedules that hit nonexistent or repeated civil times during DST transitions when IANA timezone data is available.

## Install for local development

```console
python3 -m pip install .
```

For direct source-tree use:

```console
PYTHONPATH=src python3 -m unittest discover -s tests
```

## Quick start

```python
from datetime import datetime, timezone

from pycroncage import SAAS_POLICY, audit_cron, next_runs, suggest_jittered_cron

result = audit_cron("*/10 * * * *", policy=SAAS_POLICY)
print(result.valid)
print(result.findings)

runs = next_runs(
    "0 0 29 2 *",
    count=3,
    start=datetime(2027, 1, 1, tzinfo=timezone.utc),
    policy="high_freq",
)
print(runs)

print(suggest_jittered_cron("0 * * * *", seed="tenant-482", policy="high_freq"))
```

Strict validation raises typed errors:

```python
from pycroncage import CronCageError, validate_cron

try:
    normalized = validate_cron("* * * * *", policy="saas")
except CronCageError as exc:
    print(exc.code, exc.detail, exc.field, exc.offset)
```

## Cron dialect model

Five fields are interpreted as:

```text
minute hour day-of-month month day-of-week
```

Six fields are rejected unless `allow_seconds` is enabled. When enabled they are interpreted as:

```text
second minute hour day-of-month month day-of-week
```

Supported syntax includes wildcards, comma lists, ranges, range steps, wildcard steps, three-letter month names, three-letter weekday names, and the standard macros `@yearly`, `@annually`, `@monthly`, `@weekly`, `@daily`, `@midnight`, and `@hourly`. Numeric weekday zero and seven both mean Sunday and normalize to zero.

All normalization is semantic and numeric. For example `0 0 * * 7`, `0 0 * * SUN`, and `0 0 * * 0` all normalize to `0 0 * * 0`.

Quartz modifiers are never silently accepted. When `allow_quartz` is enabled, pycroncage supports `?` as an unrestricted day marker, `L` for last day of month, `LW` for last weekday of month, `nW` for the nearest weekday to day `n`, `xL` for the last weekday `x` of a month, and `x#n` for the nth weekday `x` of a month. Quartz modifiers cannot be mixed into lists, ranges, or steps. Numeric weekdays still use the documented pycroncage Sunday-zero model, which avoids silent Quartz weekday-number confusion.

## Day-of-month and day-of-week union

When both day fields are restricted, pycroncage uses the Vixie union rule: a date matches when either field matches. This is intentional and is flagged with `PYCRONCAGE_DOM_DOW_UNION` because many users expect intersection semantics. If either field is unrestricted, the restricted field alone decides. As in Vixie cron, a day field that lists every day without a leading `*` stays restricted, so `0 0 1-31 * 1` runs every day and `0 0 * * 1` only on Mondays. One difference remains: a step such as `*/2` counts as restricted here, so `0 0 */2 * 1` matches odd days and every Monday, while Vixie cron runs it only on Mondays that fall on an odd day.

## Frequency model

`estimate_frequency` returns immutable exact UTC facts:

- `min_interval_seconds` is the minimum positive gap between two fires across the full 400-year Gregorian cycle.
- `max_runs_per_hour` is the maximum number of fires in any half-open rolling one-hour window.
- `max_runs_per_day` is the maximum number of fires in any half-open rolling 24-hour window.
- `times_per_day` is the number of distinct time-of-day instants produced on a valid date.
- `valid_date_count` is the number of matching dates in one full 400-year Gregorian cycle.
- `reachable` is false when no valid date exists.

The analysis uses direct calendar arithmetic. It does not loop forever on dates such as February 30 or April 31.

## Policies

Use one of the immutable presets or construct a validated `CronPolicy`.

| Preset | Purpose | Key behavior |
| --- | --- | --- |
| `STRICT_POLICY` | Default high-friction untrusted input | At most one fire per 900 seconds, no seconds, no Quartz, no reboot |
| `SAAS_POLICY` | Typical multi-tenant SaaS schedules | At most one fire per 300 seconds, no seconds, no Quartz, no reboot |
| `CI_POLICY` | CI and batch maintenance schedules | At most one fire per hour, at most 24 fires per day |
| `HIGH_FREQ_POLICY` | Trusted internal high-frequency runners | Seconds enabled, Quartz enabled, rate caps disabled |

`max_runs_per_hour=0` or `max_runs_per_day=0` disables that specific rate cap. `min_interval_seconds` is always enforced. Policies, findings, expressions, frequency estimates, and audit results are immutable tuple-based objects. They have no instance dictionary, resist `object.__setattr__` tampering, and copy container inputs into tuples.

`max_findings=0` is fail closed: if an audit produces even one finding, the audit raises `PYCRONCAGE_POLICY_FAIL_CLOSED` instead of silently dropping it.

## Timezones and DST

`next_runs` always returns UTC `datetime` objects. By default fields are interpreted in UTC. Pass an IANA timezone name to interpret fields in local civil time:

```python
runs = next_runs(
    "30 2 * * *",
    count=3,
    start=start,
    timezone="America/New_York",
    policy="high_freq",
)
```

During a spring-forward transition, nonexistent local times are skipped. During a fall-back transition, both occurrences of a repeated local time are returned. Audits inspect upcoming transitions and report `PYCRONCAGE_DST_NONEXISTENT` or `PYCRONCAGE_DST_AMBIGUOUS` advisories. When a non-UTC timezone is selected, audits also measure actual UTC fire instants over a forward-looking ten-year analysis window, so transition compression or repeated civil times cannot evade the configured frequency floor or rolling rate caps. If timezone data is unavailable, audit falls back to UTC samples with an explicit warning rather than crashing. Direct `next_runs` calls raise `PYCRONCAGE_TIMEZONE_UNAVAILABLE` for unavailable timezone data.

## Command line

```console
pycroncage audit '*/10 * * * *' --policy saas --json
pycroncage next '0 0 29 2 *' --policy high_freq --count 3 --from 2027-01-01T00:00:00Z
pycroncage normalize '0 0 * * SUN' --policy high_freq
pycroncage jitter '0 * * * *' --policy high_freq --seed tenant-482
```

When the expression argument is omitted, one expression is read from standard input. Input is bounded, decoded as strict UTF-8, and at most one trailing newline is removed. Other whitespace is preserved and therefore remains visible to the strict parser instead of being silently stripped.

Human-readable output is terminal-neutralized. JSON output is ASCII escaped. Audit exits with status zero for no error findings, one for invalid cron input or policy violations, and two for CLI or API misuse.

## Examples

Run these from a source checkout:

```console
PYTHONPATH=src python3 examples/audit_saas.py
PYTHONPATH=src python3 examples/next_runs.py
PYTHONPATH=src python3 examples/jitter_tenants.py
```

## Security boundary

pycroncage validates cron expressions, not the commands a surrounding system may execute. It intentionally does not accept crontab command text, shell fragments, environment assignments, comments, user fields, or multi-line crontab files. Systems that need to execute commands should keep command selection in trusted code and use pycroncage only for the untrusted schedule portion.

## License

MIT. See `LICENSE`.
