# Security policy

## Scope

pycroncage is a defensive parser, auditor, frequency limiter, and deterministic scheduler for untrusted cron expressions. Security reports are especially important for:

- Parser differentials that make a hostile expression execute more often than the audit reports.
- Injection input that survives normalization or command line output without neutralization.
- Infinite loops, unbounded memory use, or superlinear parsing behavior.
- Incorrect impossible-date, leap-year, month-boundary, DST transition-compression, or repeated-civil-time behavior.
- Mutability or caller-owned container leaks in policy and result objects.

## Reporting

Report suspected vulnerabilities privately through GitHub Security Advisories:

https://github.com/draarivpatel-ui/pycroncage/security/advisories/new

Do not open a public issue for a vulnerability that has a working exploit or affects downstream users. Use the security contact mechanism shown on the project repository page when one is available, or open a private security advisory there. Include a minimal expression, the selected policy, the pycroncage version, the Python version, expected behavior, observed behavior, and whether timezone data is involved.

## Operational guidance

- Treat cron expressions as untrusted input whenever tenants, webhook callers, AI agents, or CI configuration authors can supply them.
- Use `STRICT_POLICY` or `SAAS_POLICY` unless there is a measured need for another policy.
- Keep `allow_seconds`, `allow_quartz`, `allow_reboot`, and wraparound ranges disabled unless the calling system explicitly understands those dialects.
- Enforce audit results at admission time and again before activation.
- Keep commands out of cron expressions. pycroncage intentionally rejects command-bearing crontab lines.
- Use deterministic jitter for fleets of tenants that would otherwise fire at midnight or exactly at the top of an hour.

## Hardening notes

The parser is linear and does not use backtracking regular expressions. Input length, field length, list length, next-run count, findings count, and horizon length are bounded. Bytes-like input is size checked before copying or decoding. The public data model is immutable and tuple based. The Gregorian-cycle analysis is finite by construction.
