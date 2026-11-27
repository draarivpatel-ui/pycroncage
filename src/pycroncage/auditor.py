"""Security audit, frequency enforcement, validation, and deterministic jitter."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Iterable, List, Optional, Union

from .errors import CODE, CronCageError
from .model import CronAuditResult, CronExpression, CronFinding, CronPolicy, FrequencyEstimate
from .parser import parse_cron
from .policy import normalize_policy
from .schedule import (
    _coerce_start,
    _expression_from_input,
    _frequency_for_expression,
    _load_timezone,
    _measure_timezone_frequency,
    _time_values,
    detect_dst_hazards,
    next_runs,
)


def _finding(severity: str, code: str, message: str, field: Optional[str] = None, offset: Optional[int] = None) -> CronFinding:
    return CronFinding(severity, code, message, field, offset)


def _finding_from_error(error: CronCageError) -> CronFinding:
    return _finding("error", error.code, error.detail, error.field, error.offset)


def _cap_findings(findings: List[CronFinding], policy: CronPolicy) -> tuple:
    if len(findings) <= policy.max_findings:
        return tuple(findings)
    if policy.max_findings == 0:
        raise CronCageError(
            CODE["POLICY_FAIL_CLOSED"],
            "policy allows zero findings but the audit produced one or more findings",
            field="max_findings",
        )
    truncated = _finding(
        "error",
        CODE["FINDINGS_TRUNCATED"],
        "audit findings exceeded the configured cap and were truncated fail closed",
        field="max_findings",
    )
    if policy.max_findings == 1:
        return (truncated,)
    return tuple(findings[:policy.max_findings - 1] + [truncated])


def _thundering_herd(expression: CronExpression) -> bool:
    times = _time_values(expression)
    return bool(times) and all(value % 3600 == 0 for value in times)


def _audit_reboot(expression: CronExpression, findings: List[CronFinding]) -> FrequencyEstimate:
    findings.append(
        _finding(
            "warning",
            CODE["REBOOT_ALLOWED"],
            "@reboot is explicitly enabled but is event driven rather than periodic",
        )
    )
    return FrequencyEstimate(None, 0, 0, 0, 0, False)


def audit_cron(
    expression: object,
    policy: Union[None, str, CronPolicy] = None,
    *,
    timezone: str = "UTC",
    count: int = 3,
    start: Optional[datetime] = None,
    horizon_days: Optional[int] = None,
) -> CronAuditResult:
    """Audit a cron expression without raising for expression level failures.

    Syntax and injection failures become error findings. Caller supplied count,
    start, timezone type, and horizon type errors still raise typed exceptions
    because they are API misuse rather than untrusted cron input.
    """

    resolved = normalize_policy(policy)
    findings: List[CronFinding] = []
    parsed = None
    frequency = None
    samples = tuple()
    normalized = ""
    timezone_used = timezone if type(timezone) is str else "UTC"

    try:
        parsed = _expression_from_input(expression, resolved)
    except CronCageError as error:
        findings.append(_finding_from_error(error))

    if parsed is not None:
        normalized = parsed.normalized
        if parsed.reboot:
            frequency = _audit_reboot(parsed, findings)
        else:
            frequency = _frequency_for_expression(parsed)
            if parsed.has_seconds:
                findings.append(
                    _finding(
                        "info",
                        CODE["SECONDS_DIALECT"],
                        "six field seconds dialect was explicitly enabled and parsed unambiguously",
                    )
                )
            if parsed.uses_quartz:
                findings.append(
                    _finding(
                        "warning",
                        CODE["QUARTZ_DIALECT"],
                        "Quartz modifiers are enabled; numeric day of week values still use pycroncage Sunday zero semantics",
                    )
                )
            if parsed.dom_restricted and parsed.dow_restricted:
                findings.append(
                    _finding(
                        "warning",
                        CODE["DOM_DOW_UNION"],
                        "restricted day of month and day of week fields use Vixie union semantics",
                    )
                )
            if not frequency.reachable:
                findings.append(
                    _finding(
                        "error",
                        CODE["IMPOSSIBLE_DATE"],
                        "cron expression has no valid date in the Gregorian calendar cycle",
                    )
                )
            else:
                civil_frequency_error = False
                if frequency.min_interval_seconds is not None and frequency.min_interval_seconds < resolved.min_interval_seconds:
                    civil_frequency_error = True
                    findings.append(
                        _finding(
                            "error",
                            CODE["FREQUENCY_TOO_HIGH"],
                            "minimum interval between fires is below the policy floor",
                        )
                    )
                if resolved.max_runs_per_hour and frequency.max_runs_per_hour > resolved.max_runs_per_hour:
                    civil_frequency_error = True
                    findings.append(
                        _finding(
                            "error",
                            CODE["HOURLY_RATE_TOO_HIGH"],
                            "maximum rolling hour fire count exceeds the policy cap",
                        )
                    )
                if resolved.max_runs_per_day and frequency.max_runs_per_day > resolved.max_runs_per_day:
                    civil_frequency_error = True
                    findings.append(
                        _finding(
                            "error",
                            CODE["DAILY_RATE_TOO_HIGH"],
                            "maximum rolling day fire count exceeds the policy cap",
                        )
                    )
                if _thundering_herd(parsed):
                    findings.append(
                        _finding(
                            "warning",
                            CODE["THUNDERING_HERD"],
                            "schedule fires exactly at the top of an hour; use deterministic jitter for multi tenant workloads",
                        )
                    )
                timezone_usable = True
                try:
                    samples = next_runs(
                        parsed,
                        count=count,
                        start=start,
                        policy=resolved,
                        timezone=timezone,
                        horizon_days=horizon_days,
                    )
                except CronCageError as error:
                    if error.code == CODE["TIMEZONE_UNAVAILABLE"]:
                        timezone_usable = False
                        findings.append(
                            _finding(
                                "warning",
                                CODE["TIMEZONE_UNAVAILABLE"],
                                "IANA timezone data is unavailable; audit next run samples use UTC instead",
                            )
                        )
                        try:
                            samples = next_runs(
                                parsed,
                                count=count,
                                start=start,
                                policy=resolved,
                                timezone="UTC",
                                horizon_days=horizon_days,
                            )
                        except CronCageError as utc_error:
                            if utc_error.code == CODE["NO_RUN_IN_HORIZON"]:
                                findings.append(_finding_from_error(utc_error))
                            else:
                                raise
                        else:
                            timezone_used = "UTC"
                    elif error.code == CODE["INVALID_TIMEZONE"]:
                        findings.append(_finding_from_error(error))
                        timezone_usable = False
                    elif error.code == CODE["NO_RUN_IN_HORIZON"]:
                        findings.append(_finding_from_error(error))
                    else:
                        raise
                if timezone_usable and timezone.upper() not in ("UTC", "Z", "ETC/UTC"):
                    try:
                        timezone_object = _load_timezone(timezone)
                        hazards = detect_dst_hazards(parsed, timezone, start=start, policy=resolved)
                    except CronCageError as hazard_error:
                        if hazard_error.code != CODE["TIMEZONE_UNAVAILABLE"]:
                            raise
                        findings.append(
                            _finding(
                                "warning",
                                CODE["TIMEZONE_UNAVAILABLE"],
                                "IANA timezone data disappeared during DST analysis; UTC results remain available",
                            )
                        )
                    else:
                        seen_hazard_codes = set()
                        for hazard in hazards:
                            if hazard.code in seen_hazard_codes:
                                continue
                            seen_hazard_codes.add(hazard.code)
                            if hazard.code == CODE["DST_NONEXISTENT"]:
                                message = "schedule hits a nonexistent local time during a timezone transition"
                            else:
                                message = "schedule hits a repeated local time during a timezone transition"
                            findings.append(_finding("warning", hazard.code, message))
                        measurement_needed = (
                            resolved.min_interval_seconds > 1
                            or bool(resolved.max_runs_per_hour)
                            or bool(resolved.max_runs_per_day)
                        )
                        if measurement_needed and not civil_frequency_error:
                            measurement_start = _coerce_start(start)
                            observed = _measure_timezone_frequency(parsed, measurement_start, timezone_object)
                            if observed.min_interval_seconds is not None and observed.min_interval_seconds < resolved.min_interval_seconds:
                                findings.append(
                                    _finding(
                                        "error",
                                        CODE["FREQUENCY_TOO_HIGH"],
                                        "minimum interval between actual UTC fires in the requested timezone is below the policy floor",
                                    )
                                )
                            if resolved.max_runs_per_hour and observed.max_runs_per_hour > resolved.max_runs_per_hour:
                                findings.append(
                                    _finding(
                                        "error",
                                        CODE["HOURLY_RATE_TOO_HIGH"],
                                        "maximum rolling hour fire count in the requested timezone exceeds the policy cap",
                                    )
                                )
                            if resolved.max_runs_per_day and observed.max_runs_per_day > resolved.max_runs_per_day:
                                findings.append(
                                    _finding(
                                        "error",
                                        CODE["DAILY_RATE_TOO_HIGH"],
                                        "maximum rolling day fire count in the requested timezone exceeds the policy cap",
                                    )
                                )

    capped = _cap_findings(findings, resolved)
    valid = not any(item.severity == "error" for item in capped)
    return CronAuditResult(normalized, valid, capped, frequency, timezone_used, samples)


def validate_cron(expression: object, policy: Union[None, str, CronPolicy] = None, **audit_options) -> str:
    """Validate syntax and security policy, returning the canonical expression.

    The first error finding is raised as a typed ``CronCageError``. Advisory
    warnings do not prevent validation.
    """

    result = audit_cron(expression, policy=policy, **audit_options)
    if result.valid:
        return result.expression
    for finding in result.findings:
        if finding.severity == "error":
            raise CronCageError(finding.code, finding.message, field=finding.field, offset=finding.offset)
    raise CronCageError(CODE["INVALID_INPUT"], "cron expression failed validation")


def is_safe_cron(expression: object, policy: Union[None, str, CronPolicy] = None, **audit_options) -> bool:
    """Return whether an expression has no error findings under the policy."""

    try:
        return audit_cron(expression, policy=policy, **audit_options).valid
    except CronCageError:
        return False


def _seed_bytes(seed: object) -> bytes:
    if type(seed) is str:
        if not seed or len(seed) > 256 or any(ord(character) < 0x20 or ord(character) == 0x7F for character in seed):
            raise CronCageError(CODE["INVALID_SEED"], "seed must be a bounded printable string", field="seed")
        return seed.encode("utf-8", "strict")
    if type(seed) is int and not isinstance(seed, bool):
        if seed < 0 or seed > 999999999999999999999999:
            raise CronCageError(CODE["INVALID_SEED"], "integer seeds must be nonnegative and bounded", field="seed")
        return str(seed).encode("ascii")
    if type(seed) in (bytes, bytearray):
        if not seed or len(seed) > 256:
            raise CronCageError(CODE["INVALID_SEED"], "byte seeds must be nonempty and bounded", field="seed")
        return bytes(seed)
    if type(seed) is memoryview:
        try:
            if seed.ndim != 1 or seed.format not in ("B", "b", "c") or not seed.contiguous or seed.nbytes == 0 or seed.nbytes > 256:
                raise CronCageError(CODE["INVALID_SEED"], "memoryview seeds must be contiguous bounded bytes", field="seed")
            return seed.tobytes()
        except ValueError:
            raise CronCageError(CODE["INPUT_RELEASED"], "seed memoryview has been released", field="seed")
    raise CronCageError(CODE["INVALID_SEED"], "seed must be a string, integer, or bytes-like object", field="seed")


def suggest_jittered_cron(expression: object, seed: object, policy: Union[None, str, CronPolicy] = None) -> str:
    """Suggest a deterministic minute jitter for exact top of hour schedules.

    Non matching schedules are returned in canonical form unchanged. The hash
    input includes both the seed and canonical schedule, so one tenant seed can
    still spread different schedules deterministically.
    """

    resolved = normalize_policy(policy)
    parsed = _expression_from_input(expression, resolved)
    if parsed.reboot:
        raise CronCageError(CODE["UNSUPPORTED_SCHEDULE"], "@reboot cannot be jittered as a periodic cron schedule")
    validate_cron(parsed, policy=resolved)
    if len(parsed.minutes) != 1 or parsed.minutes[0] != 0:
        return parsed.normalized
    seed_material = _seed_bytes(seed)
    digest = hashlib.sha256(seed_material + b"\x00" + parsed.normalized.encode("ascii")).digest()
    minute = 1 + digest[0] % 59
    fields = parsed.normalized.split(" ")
    minute_index = 1 if parsed.has_seconds else 0
    fields[minute_index] = str(minute)
    candidate = " ".join(fields)
    canonical = validate_cron(candidate, policy=resolved)
    original_frequency = _frequency_for_expression(parsed)
    candidate_frequency = _frequency_for_expression(parse_cron(canonical, policy=resolved))
    minima = (original_frequency.min_interval_seconds, candidate_frequency.min_interval_seconds)
    if minima[0] is not None and minima[1] is not None and minima[1] < minima[0]:
        raise CronCageError(CODE["JITTER_UNSAFE"], "deterministic jitter would decrease the minimum fire interval")
    if (
        candidate_frequency.max_runs_per_hour > original_frequency.max_runs_per_hour
        or candidate_frequency.max_runs_per_day > original_frequency.max_runs_per_day
        or candidate_frequency.times_per_day > original_frequency.times_per_day
    ):
        raise CronCageError(CODE["JITTER_UNSAFE"], "deterministic jitter would increase schedule frequency")
    return canonical
