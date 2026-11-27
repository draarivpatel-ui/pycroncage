# Contributing

## Development setup

Use Python 3.9 or newer. The package has no runtime dependencies.

```console
PYTHONPATH=src python3 -m unittest discover -s tests
```

Before sending a change, also run the examples and build checks:

```console
PYTHONPATH=src python3 examples/audit_saas.py
PYTHONPATH=src python3 examples/next_runs.py
PYTHONPATH=src python3 examples/jitter_tenants.py
python3 -m build
python3 scripts/check_dist.py dist
```

## Rules for changes

- Keep the runtime dependency free.
- Keep Python 3.9 compatibility.
- Keep parsing linear and iterative. Do not introduce backtracking regular expressions.
- Keep all public policy, finding, expression, frequency, and audit objects immutable.
- Preserve strict UTF-8 and bounded input behavior for strings and bytes-like objects.
- Add regression tests for every parser, frequency, calendar, DST, CLI, or immutability fix.
- Do not weaken injection rejection to accept shell commands, crontab environment assignments, comments, or multi-line input.
- Keep deterministic behavior. Given the same expression, policy, start instant, timezone, count, and horizon, output must not change.

## Test expectations

The test suite is systematic as well as example based. Matrix-generated tests are intentional: they provide broad boundary coverage for every minute, hour, day, month, weekday, step, and many hostile fragments while remaining deterministic. A change that alters canonical output should update explicit expectations only after the semantic impact is understood.
