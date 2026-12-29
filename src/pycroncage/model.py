"""Immutable public data model for pycroncage.

The public objects are tuple subclasses rather than ordinary mutable objects.
They have no instance dictionary, so direct attribute assignment and
``object.__setattr__`` both fail. Container fields are copied into tuples at
construction time so caller owned mutable objects cannot leak into a result.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, NamedTuple, Optional, Tuple

from .errors import CODE, CronCageError

_POLICY_FIELDS = (
    "allow_seconds",
    "allow_quartz",
    "allow_reboot",
    "allow_wraparound_ranges",
    "min_interval_seconds",
    "max_runs_per_hour",
    "max_runs_per_day",
    "max_expression_length",
    "max_field_length",
    "max_list_items",
    "max_findings",
    "max_next_runs",
    "horizon_days",
)


class _CronPolicyBase(NamedTuple):
    allow_seconds: bool = False
    allow_quartz: bool = False
    allow_reboot: bool = False
    allow_wraparound_ranges: bool = False
    min_interval_seconds: int = 300
    max_runs_per_hour: int = 12
    max_runs_per_day: int = 288
    max_expression_length: int = 256
    max_field_length: int = 96
    max_list_items: int = 32
    max_findings: int = 32
    max_next_runs: int = 128
    horizon_days: int = 3650


def _invalid_policy(message: str, field: Optional[str] = None) -> CronCageError:
    return CronCageError(CODE["INVALID_POLICY"], message, field=field)


def _bool_value(name: str, value: Any) -> bool:
    if type(value) is not bool:
        raise _invalid_policy(name + " must be a boolean", name)
    return value


def _int_value(name: str, value: Any, minimum: int, maximum: int) -> int:
    if type(value) is not int or value < minimum or value > maximum:
        raise _invalid_policy(
            name + " must be an integer between " + str(minimum) + " and " + str(maximum),
            name,
        )
    return value




def _validated_replace(instance: Any, fields: Tuple[str, ...], constructor: Any, changes: Any) -> Any:
    unknown = sorted(set(changes) - set(fields))
    if unknown:
        raise _invalid_policy("unknown immutable object fields: " + ",".join(unknown), unknown[0])
    values = dict(zip(fields, tuple(instance)))
    values.update(changes)
    return constructor(**values)


class CronPolicy(_CronPolicyBase):
    """Immutable frequency, dialect, input size, and findings policy.

    A value of zero for ``max_runs_per_hour`` or ``max_runs_per_day`` disables
    that specific rate cap. ``min_interval_seconds`` is always enforced and
    therefore has a minimum value of one second.
    """

    __slots__ = ()

    def __new__(
        cls,
        allow_seconds: bool = False,
        allow_quartz: bool = False,
        allow_reboot: bool = False,
        allow_wraparound_ranges: bool = False,
        min_interval_seconds: int = 300,
        max_runs_per_hour: int = 12,
        max_runs_per_day: int = 288,
        max_expression_length: int = 256,
        max_field_length: int = 96,
        max_list_items: int = 32,
        max_findings: int = 32,
        max_next_runs: int = 128,
        horizon_days: int = 3650,
    ) -> "CronPolicy":
        allow_seconds = _bool_value("allow_seconds", allow_seconds)
        allow_quartz = _bool_value("allow_quartz", allow_quartz)
        allow_reboot = _bool_value("allow_reboot", allow_reboot)
        allow_wraparound_ranges = _bool_value("allow_wraparound_ranges", allow_wraparound_ranges)
        min_interval_seconds = _int_value("min_interval_seconds", min_interval_seconds, 1, 31536000)
        max_runs_per_hour = _int_value("max_runs_per_hour", max_runs_per_hour, 0, 3600)
        max_runs_per_day = _int_value("max_runs_per_day", max_runs_per_day, 0, 86400)
        max_expression_length = _int_value("max_expression_length", max_expression_length, 16, 4096)
        max_field_length = _int_value("max_field_length", max_field_length, 4, 1024)
        max_list_items = _int_value("max_list_items", max_list_items, 1, 256)
        max_findings = _int_value("max_findings", max_findings, 0, 1024)
        max_next_runs = _int_value("max_next_runs", max_next_runs, 1, 1024)
        horizon_days = _int_value("horizon_days", horizon_days, 1, 146097)
        if max_field_length > max_expression_length:
            raise _invalid_policy("max_field_length cannot exceed max_expression_length", "max_field_length")
        return super(CronPolicy, cls).__new__(
            cls,
            allow_seconds,
            allow_quartz,
            allow_reboot,
            allow_wraparound_ranges,
            min_interval_seconds,
            max_runs_per_hour,
            max_runs_per_day,
            max_expression_length,
            max_field_length,
            max_list_items,
            max_findings,
            max_next_runs,
            horizon_days,
        )

    @classmethod
    def _make(cls, iterable: Iterable[Any]) -> "CronPolicy":
        values = tuple(iterable)
        return cls(*values)

    def _replace(self, **changes: Any) -> "CronPolicy":
        return self.replace(**changes)

    def replace(self, **changes: Any) -> "CronPolicy":
        unknown = sorted(set(changes) - set(_POLICY_FIELDS))
        if unknown:
            raise _invalid_policy("unknown policy fields: " + ",".join(unknown), unknown[0])
        values = dict(zip(_POLICY_FIELDS, tuple(self)))
        values.update(changes)
        return CronPolicy(**values)


class _CronFindingBase(NamedTuple):
    severity: str
    code: str
    message: str
    field: Optional[str] = None
    offset: Optional[int] = None


class CronFinding(_CronFindingBase):
    """One immutable machine readable audit finding."""

    __slots__ = ()

    def __new__(cls, severity: str, code: str, message: str, field: Optional[str] = None, offset: Optional[int] = None) -> "CronFinding":
        if severity not in ("error", "warning", "info"):
            raise _invalid_policy("finding severity must be error, warning, or info", "severity")
        if type(code) is not str or not code.startswith("PYCRONCAGE_"):
            raise _invalid_policy("finding code must be a stable pycroncage code", "code")
        if type(message) is not str or not message:
            raise _invalid_policy("finding message must be a nonempty string", "message")
        if field is not None and type(field) is not str:
            raise _invalid_policy("finding field must be a string or None", "field")
        if offset is not None and (type(offset) is not int or offset < 0):
            raise _invalid_policy("finding offset must be a nonnegative integer or None", "offset")
        return super(CronFinding, cls).__new__(cls, severity, code, message, field, offset)

    @classmethod
    def _make(cls, iterable: Iterable[Any]) -> "CronFinding":
        return cls(*tuple(iterable))

    def _replace(self, **changes: Any) -> "CronFinding":
        return _validated_replace(self, ("severity", "code", "message", "field", "offset"), CronFinding, changes)


class _FrequencyBase(NamedTuple):
    min_interval_seconds: Optional[int]
    max_runs_per_hour: int
    max_runs_per_day: int
    times_per_day: int
    valid_date_count: int
    reachable: bool


class FrequencyEstimate(_FrequencyBase):
    """Exact UTC frequency facts for a cron schedule in the Gregorian cycle."""

    __slots__ = ()

    def __new__(
        cls,
        min_interval_seconds: Optional[int],
        max_runs_per_hour: int,
        max_runs_per_day: int,
        times_per_day: int,
        valid_date_count: int,
        reachable: bool,
    ) -> "FrequencyEstimate":
        if min_interval_seconds is not None and (type(min_interval_seconds) is not int or min_interval_seconds < 1):
            raise _invalid_policy("min_interval_seconds must be a positive integer or None", "min_interval_seconds")
        for name, value in (
            ("max_runs_per_hour", max_runs_per_hour),
            ("max_runs_per_day", max_runs_per_day),
            ("times_per_day", times_per_day),
            ("valid_date_count", valid_date_count),
        ):
            if type(value) is not int or value < 0:
                raise _invalid_policy(name + " must be a nonnegative integer", name)
        if type(reachable) is not bool:
            raise _invalid_policy("reachable must be a boolean", "reachable")
        return super(FrequencyEstimate, cls).__new__(
            cls,
            min_interval_seconds,
            max_runs_per_hour,
            max_runs_per_day,
            times_per_day,
            valid_date_count,
            reachable,
        )

    @classmethod
    def _make(cls, iterable: Iterable[Any]) -> "FrequencyEstimate":
        return cls(*tuple(iterable))

    def _replace(self, **changes: Any) -> "FrequencyEstimate":
        return _validated_replace(
            self,
            ("min_interval_seconds", "max_runs_per_hour", "max_runs_per_day", "times_per_day", "valid_date_count", "reachable"),
            FrequencyEstimate,
            changes,
        )


_EXPRESSION_FIELDS = (
    "original",
    "normalized",
    "field_count",
    "has_seconds",
    "macro",
    "reboot",
    "seconds",
    "minutes",
    "hours",
    "months",
    "dom_any",
    "dom_values",
    "dom_last",
    "dom_last_weekday",
    "dom_nearest_weekdays",
    "dow_any",
    "dow_values",
    "dow_last_values",
    "dow_nth_values",
    "quartz_features",
)


class _CronExpressionBase(NamedTuple):
    original: str
    normalized: str
    field_count: int
    has_seconds: bool
    macro: Optional[str]
    reboot: bool
    seconds: Tuple[int, ...]
    minutes: Tuple[int, ...]
    hours: Tuple[int, ...]
    months: Tuple[int, ...]
    dom_any: bool
    dom_values: Tuple[int, ...]
    dom_last: bool
    dom_last_weekday: bool
    dom_nearest_weekdays: Tuple[int, ...]
    dow_any: bool
    dow_values: Tuple[int, ...]
    dow_last_values: Tuple[int, ...]
    dow_nth_values: Tuple[Tuple[int, int], ...]
    quartz_features: Tuple[str, ...]


def _tuple_of_ints(name: str, value: Iterable[int], minimum: int, maximum: int) -> Tuple[int, ...]:
    items = tuple(value)
    for item in items:
        if type(item) is not int or item < minimum or item > maximum:
            raise _invalid_policy(name + " entries must be integers in range", name)
    if items != tuple(sorted(items)) or len(set(items)) != len(items):
        raise _invalid_policy(name + " entries must be sorted and unique", name)
    return items


class CronExpression(_CronExpressionBase):
    """Immutable parsed cron expression in canonical numeric form.

    Day of week values use the Vixie numbering used by pycroncage everywhere:
    zero is Sunday and six is Saturday. An input seven is normalized to zero.
    """

    __slots__ = ()

    def __new__(
        cls,
        original: str,
        normalized: str,
        field_count: int,
        has_seconds: bool,
        macro: Optional[str],
        reboot: bool,
        seconds: Iterable[int],
        minutes: Iterable[int],
        hours: Iterable[int],
        months: Iterable[int],
        dom_any: bool,
        dom_values: Iterable[int],
        dom_last: bool,
        dom_last_weekday: bool,
        dom_nearest_weekdays: Iterable[int],
        dow_any: bool,
        dow_values: Iterable[int],
        dow_last_values: Iterable[int],
        dow_nth_values: Iterable[Tuple[int, int]],
        quartz_features: Iterable[str],
    ) -> "CronExpression":
        if type(original) is not str or type(normalized) is not str:
            raise _invalid_policy("expression text must be a string", "expression")
        if type(field_count) is not int or field_count not in (0, 5, 6):
            raise _invalid_policy("field_count must be zero, five, or six", "field_count")
        for name, value in (("has_seconds", has_seconds), ("reboot", reboot), ("dom_any", dom_any), ("dom_last", dom_last), ("dom_last_weekday", dom_last_weekday), ("dow_any", dow_any)):
            if type(value) is not bool:
                raise _invalid_policy(name + " must be a boolean", name)
        if macro is not None and type(macro) is not str:
            raise _invalid_policy("macro must be a string or None", "macro")
        for label, text_value in (("original", original), ("normalized", normalized)):
            if any((ord(character) < 0x20 and not (label == "original" and character == "\t")) or ord(character) > 0x7E for character in text_value):
                raise _invalid_policy(label + " must contain printable ASCII only", label)
        if reboot:
            if field_count != 0:
                raise _invalid_policy("reboot expressions must have field_count zero", "field_count")
        else:
            if field_count not in (5, 6):
                raise _invalid_policy("periodic expressions must have five or six fields", "field_count")
            if has_seconds != (field_count == 6):
                raise _invalid_policy("has_seconds must match the six field shape", "has_seconds")
        nth_items = []
        for item in tuple(dow_nth_values):
            pair = tuple(item)
            if len(pair) != 2 or type(pair[0]) is not int or type(pair[1]) is not int:
                raise _invalid_policy("dow_nth_values entries must be integer pairs", "dow_nth_values")
            if pair[0] < 0 or pair[0] > 6 or pair[1] < 1 or pair[1] > 5:
                raise _invalid_policy("dow_nth_values entries are out of range", "dow_nth_values")
            nth_items.append((pair[0], pair[1]))
        features = tuple(quartz_features)
        for feature in features:
            if type(feature) is not str:
                raise _invalid_policy("quartz_features entries must be strings", "quartz_features")
        seconds_tuple = _tuple_of_ints("seconds", seconds, 0, 59)
        minutes_tuple = _tuple_of_ints("minutes", minutes, 0, 59)
        hours_tuple = _tuple_of_ints("hours", hours, 0, 23)
        months_tuple = _tuple_of_ints("months", months, 1, 12)
        if not reboot and (not seconds_tuple or not minutes_tuple or not hours_tuple or not months_tuple):
            raise _invalid_policy("periodic expressions require nonempty time and month fields", "expression")
        if reboot and (seconds_tuple or minutes_tuple or hours_tuple or months_tuple):
            raise _invalid_policy("reboot expressions cannot carry periodic time fields", "expression")
        return super(CronExpression, cls).__new__(
            cls,
            original,
            normalized,
            field_count,
            has_seconds,
            macro,
            reboot,
            seconds_tuple,
            minutes_tuple,
            hours_tuple,
            months_tuple,
            dom_any,
            _tuple_of_ints("dom_values", dom_values, 1, 31),
            dom_last,
            dom_last_weekday,
            _tuple_of_ints("dom_nearest_weekdays", dom_nearest_weekdays, 1, 31),
            dow_any,
            _tuple_of_ints("dow_values", dow_values, 0, 6),
            _tuple_of_ints("dow_last_values", dow_last_values, 0, 6),
            tuple(nth_items),
            features,
        )

    @classmethod
    def _make(cls, iterable: Iterable[Any]) -> "CronExpression":
        return cls(*tuple(iterable))

    def _replace(self, **changes: Any) -> "CronExpression":
        return _validated_replace(self, _EXPRESSION_FIELDS, CronExpression, changes)

    @property
    def uses_quartz(self) -> bool:
        return bool(self.quartz_features)

    @property
    def time_count(self) -> int:
        if self.reboot:
            return 0
        return len(self.seconds) * len(self.minutes) * len(self.hours)

    @property
    def dom_restricted(self) -> bool:
        return not self.dom_any

    @property
    def dow_restricted(self) -> bool:
        return not self.dow_any


class _AuditBase(NamedTuple):
    expression: str
    valid: bool
    findings: Tuple[CronFinding, ...]
    frequency: Optional[FrequencyEstimate]
    timezone: str
    next_runs: Tuple[datetime, ...]


class CronAuditResult(_AuditBase):
    """Immutable audit output with copied findings and UTC next run samples."""

    __slots__ = ()

    def __new__(cls, expression: str, valid: bool, findings: Iterable[CronFinding], frequency: Optional[FrequencyEstimate], timezone: str, next_runs: Iterable[datetime]) -> "CronAuditResult":
        if type(expression) is not str:
            raise _invalid_policy("result expression must be a string", "expression")
        if type(valid) is not bool:
            raise _invalid_policy("result valid must be a boolean", "valid")
        copied_findings = tuple(findings)
        for finding in copied_findings:
            if not isinstance(finding, CronFinding):
                raise _invalid_policy("findings must contain CronFinding objects", "findings")
        if frequency is not None and not isinstance(frequency, FrequencyEstimate):
            raise _invalid_policy("frequency must be a FrequencyEstimate or None", "frequency")
        if type(timezone) is not str:
            raise _invalid_policy("timezone must be a string", "timezone")
        return super(CronAuditResult, cls).__new__(
            cls,
            expression,
            valid,
            copied_findings,
            frequency,
            timezone,
            tuple(next_runs),
        )

    @classmethod
    def _make(cls, iterable: Iterable[Any]) -> "CronAuditResult":
        return cls(*tuple(iterable))

    def _replace(self, **changes: Any) -> "CronAuditResult":
        return _validated_replace(
            self,
            ("expression", "valid", "findings", "frequency", "timezone", "next_runs"),
            CronAuditResult,
            changes,
        )
