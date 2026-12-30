"""Command line interface for pycroncage."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone as utc_timezone
from typing import Any, Dict, List, Optional

from . import __version__
from ._terminal import neutralize_terminal
from .auditor import audit_cron, suggest_jittered_cron
from .errors import CODE, CronCageError
from .parser import parse_cron
from .policy import get_policy
from .schedule import next_runs

UTC = utc_timezone.utc


class SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        self.exit(2, neutralize_terminal(self.prog + ": error: " + message) + "\n")


def _print_stdout(text: str) -> None:
    sys.stdout.write(neutralize_terminal(text) + "\n")


def _print_stderr(text: str) -> None:
    sys.stderr.write(neutralize_terminal(text) + "\n")


def _read_stdin(max_expression_length: int) -> str:
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise CronCageError(CODE["INVALID_INPUT"], "stdin does not expose a byte stream")
    data = stream.read(max_expression_length + 2)
    if len(data) > max_expression_length + 1:
        raise CronCageError(CODE["EXPRESSION_TOO_LONG"], "stdin cron expression exceeds the configured length bound")
    try:
        text = data.decode("utf-8", "strict")
    except UnicodeDecodeError as exc:
        raise CronCageError(CODE["INVALID_UTF8"], "stdin is not strict UTF-8", offset=exc.start)
    if text.endswith("\n"):
        text = text[:-1]
    if not text:
        raise CronCageError(CODE["EMPTY_FIELD"], "no cron expression was supplied")
    return text


def _expression_argument(args: argparse.Namespace, policy) -> str:
    if args.expression is not None:
        if args.expression == "":
            raise CronCageError(CODE["EMPTY_FIELD"], "no cron expression was supplied")
        return args.expression
    return _read_stdin(policy.max_expression_length)


def _parse_start(value: Optional[str]) -> Optional[datetime]:
    if value is None:
        return None
    if type(value) is not str or not value or len(value) > 64:
        raise CronCageError(CODE["INVALID_START"], "start timestamp must be a bounded ISO 8601 string", field="from")
    if any(ord(character) < 0x21 or ord(character) > 0x7E for character in value):
        raise CronCageError(CODE["INVALID_START"], "start timestamp must be printable ASCII", field="from")
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise CronCageError(CODE["INVALID_START"], "start timestamp is not valid ISO 8601", field="from")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return parsed.replace(tzinfo=UTC)
    try:
        return parsed.astimezone(UTC)
    except (OverflowError, OSError, ValueError):
        raise CronCageError(CODE["INVALID_START"], "start timestamp cannot be represented in UTC", field="from")


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _finding_dict(finding) -> Dict[str, Any]:
    return {
        "severity": finding.severity,
        "code": finding.code,
        "message": finding.message,
        "field": finding.field,
        "offset": finding.offset,
    }


def _frequency_dict(frequency) -> Optional[Dict[str, Any]]:
    if frequency is None:
        return None
    return {
        "min_interval_seconds": frequency.min_interval_seconds,
        "max_runs_per_hour": frequency.max_runs_per_hour,
        "max_runs_per_day": frequency.max_runs_per_day,
        "times_per_day": frequency.times_per_day,
        "valid_date_count": frequency.valid_date_count,
        "reachable": frequency.reachable,
    }


def _audit_json(result) -> str:
    payload = {
        "expression": result.expression,
        "valid": result.valid,
        "timezone": result.timezone,
        "findings": [_finding_dict(item) for item in result.findings],
        "frequency": _frequency_dict(result.frequency),
        "next_runs": [_iso_utc(item) for item in result.next_runs],
    }
    return json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _handle_audit(args: argparse.Namespace) -> int:
    policy = get_policy(args.policy)
    expression = _expression_argument(args, policy)
    result = audit_cron(
        expression,
        policy=policy,
        timezone=args.timezone,
        count=args.count,
        start=_parse_start(args.start),
        horizon_days=args.horizon_days,
    )
    if args.json:
        sys.stdout.write(_audit_json(result) + "\n")
    else:
        _print_stdout("valid: " + ("yes" if result.valid else "no"))
        _print_stdout("normalized: " + (result.expression or "<none>"))
        if result.frequency is not None:
            _print_stdout("min_interval_seconds: " + str(result.frequency.min_interval_seconds))
            _print_stdout("max_runs_per_hour: " + str(result.frequency.max_runs_per_hour))
            _print_stdout("max_runs_per_day: " + str(result.frequency.max_runs_per_day))
        for item in result.next_runs:
            _print_stdout("next_run: " + _iso_utc(item))
        for item in result.findings:
            _print_stdout("finding: " + item.severity + " " + item.code + " " + item.message)
    return 0 if result.valid else 1


def _handle_next(args: argparse.Namespace) -> int:
    policy = get_policy(args.policy)
    expression = _expression_argument(args, policy)
    try:
        runs = next_runs(
            expression,
            count=args.count,
            start=_parse_start(args.start),
            policy=policy,
            timezone=args.timezone,
            horizon_days=args.horizon_days,
        )
    except CronCageError as error:
        if error.code in (CODE["NO_RUN_IN_HORIZON"], CODE["UNSUPPORTED_SCHEDULE"]):
            _print_stderr(error.code + ": " + error.detail)
            return 1
        raise
    if args.json:
        sys.stdout.write(json.dumps([_iso_utc(item) for item in runs], ensure_ascii=True) + "\n")
    else:
        for item in runs:
            _print_stdout(_iso_utc(item))
    return 0


def _handle_normalize(args: argparse.Namespace) -> int:
    policy = get_policy(args.policy)
    expression = _expression_argument(args, policy)
    try:
        parsed = parse_cron(expression, policy=policy)
    except CronCageError as error:
        _print_stderr(error.code + ": " + error.detail)
        return 1
    if args.json:
        sys.stdout.write(json.dumps({"normalized": parsed.normalized}, ensure_ascii=True, sort_keys=True) + "\n")
    else:
        _print_stdout(parsed.normalized)
    return 0


def _handle_jitter(args: argparse.Namespace) -> int:
    policy = get_policy(args.policy)
    expression = _expression_argument(args, policy)
    try:
        jittered = suggest_jittered_cron(expression, args.seed, policy=policy)
    except CronCageError as error:
        _print_stderr(error.code + ": " + error.detail)
        return 1
    if args.json:
        sys.stdout.write(json.dumps({"jittered": jittered}, ensure_ascii=True, sort_keys=True) + "\n")
    else:
        _print_stdout(jittered)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = SafeArgumentParser(
        prog="pycroncage",
        description="Cron expression security firewall, frequency limiter, and deterministic next run validator",
    )
    parser.add_argument("--version", action="version", version="pycroncage " + __version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    def shared(command_parser: argparse.ArgumentParser, include_seed: bool = False) -> None:
        command_parser.add_argument("expression", nargs="?", help="cron expression, or stdin when omitted")
        command_parser.add_argument("--policy", default="strict", choices=("strict", "saas", "ci", "high_freq", "high-freq"), help="policy preset")
        command_parser.add_argument("--json", action="store_true", help="write machine readable JSON")
        if include_seed:
            command_parser.add_argument("--seed", required=True, help="deterministic tenant or schedule seed")

    audit_parser = subparsers.add_parser("audit", help="audit cron security and frequency")
    shared(audit_parser)
    audit_parser.add_argument("--count", type=int, default=3, help="number of next run samples")
    audit_parser.add_argument("--from", dest="start", help="strict lower bound as ISO 8601")
    audit_parser.add_argument("--timezone", default="UTC", help="IANA timezone for local cron evaluation")
    audit_parser.add_argument("--horizon-days", type=int, help="bounded search horizon in days")
    audit_parser.set_defaults(handler=_handle_audit)

    next_parser = subparsers.add_parser("next", help="compute deterministic next fire instants in UTC")
    shared(next_parser)
    next_parser.add_argument("--count", type=int, default=1, help="number of fire instants")
    next_parser.add_argument("--from", dest="start", help="strict lower bound as ISO 8601")
    next_parser.add_argument("--timezone", default="UTC", help="IANA timezone for local cron evaluation")
    next_parser.add_argument("--horizon-days", type=int, help="bounded search horizon in days")
    next_parser.set_defaults(handler=_handle_next)

    normalize_parser = subparsers.add_parser("normalize", help="canonicalize cron syntax")
    shared(normalize_parser)
    normalize_parser.set_defaults(handler=_handle_normalize)

    jitter_parser = subparsers.add_parser("jitter", help="suggest deterministic top of hour jitter")
    shared(jitter_parser, include_seed=True)
    jitter_parser.set_defaults(handler=_handle_jitter)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    if argv is None:
        # Only as a command: a program that calls main([...]) keeps its own streams.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(newline="\n")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except CronCageError as error:
        _print_stderr(error.code + ": " + error.detail)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
