"""Deterministic cron calendar mathematics, frequency analysis, and next run calculation."""
from __future__ import annotations

import calendar
import heapq
from bisect import bisect_left, bisect_right
from datetime import date, datetime, time as datetime_time, timedelta, timezone as utc_timezone
from functools import lru_cache
from typing import Iterable, Iterator, NamedTuple, Optional, Tuple, Union

from .errors import CODE, CronCageError
from .model import CronExpression, CronPolicy, FrequencyEstimate
from .parser import parse_cron
from .policy import normalize_policy

UTC = utc_timezone.utc
_GREGORIAN_CYCLE_DAYS = 146097
_CYCLE_START_YEAR = 2000
_CYCLE_END_YEAR = 2399


class _CalendarFacts(NamedTuple):
    valid_date_count: int
    minimum_gap_days: Optional[int]
    adjacent_valid_days: bool




class _DayRule(NamedTuple):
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
    reboot: bool = False

    @property
    def dom_restricted(self) -> bool:
        return not self.dom_any

    @property
    def dow_restricted(self) -> bool:
        return not self.dow_any


class DstHazard(NamedTuple):
    code: str
    transition_utc: str


def _cron_dow(day: date) -> int:
    return (day.weekday() + 1) % 7


def _nearest_weekday_day(year: int, month: int, wanted_day: int) -> Optional[int]:
    month_days = calendar.monthrange(year, month)[1]
    if wanted_day > month_days:
        return None
    value = date(year, month, wanted_day)
    weekday = value.weekday()
    if weekday < 5:
        return value.day
    if weekday == 5:
        if wanted_day == 1:
            return wanted_day + 2
        return wanted_day - 1
    if wanted_day == month_days:
        return wanted_day - 2
    return wanted_day + 1


def _last_weekday_day(year: int, month: int) -> int:
    month_days = calendar.monthrange(year, month)[1]
    value = date(year, month, month_days)
    while value.weekday() >= 5:
        value -= timedelta(days=1)
    return value.day


def _last_dow_day(year: int, month: int, dow: int) -> int:
    month_days = calendar.monthrange(year, month)[1]
    value = date(year, month, month_days)
    while _cron_dow(value) != dow:
        value -= timedelta(days=1)
    return value.day


def _nth_dow_day(year: int, month: int, dow: int, nth: int) -> Optional[int]:
    month_days = calendar.monthrange(year, month)[1]
    seen = 0
    for day in range(1, month_days + 1):
        if _cron_dow(date(year, month, day)) == dow:
            seen += 1
            if seen == nth:
                return day
    return None


def _dom_matches(expression: CronExpression, value: date) -> bool:
    if expression.dom_any:
        return True
    if value.day in expression.dom_values:
        return True
    month_days = calendar.monthrange(value.year, value.month)[1]
    if expression.dom_last and value.day == month_days:
        return True
    if expression.dom_last_weekday and value.day == _last_weekday_day(value.year, value.month):
        return True
    for wanted in expression.dom_nearest_weekdays:
        nearest = _nearest_weekday_day(value.year, value.month, wanted)
        if nearest is not None and value.day == nearest:
            return True
    return False


def _dow_matches(expression: CronExpression, value: date) -> bool:
    if expression.dow_any:
        return True
    dow = _cron_dow(value)
    if dow in expression.dow_values:
        return True
    for last_dow in expression.dow_last_values:
        if dow == last_dow and value.day == _last_dow_day(value.year, value.month, last_dow):
            return True
    for nth_dow, nth in expression.dow_nth_values:
        if dow != nth_dow:
            continue
        nth_day = _nth_dow_day(value.year, value.month, nth_dow, nth)
        if nth_day is not None and value.day == nth_day:
            return True
    return False


def day_matches(expression: CronExpression, value: date) -> bool:
    """Evaluate Vixie day of month plus day of week union semantics."""

    if expression.reboot or value.month not in expression.months:
        return False
    dom_match = _dom_matches(expression, value)
    dow_match = _dow_matches(expression, value)
    if expression.dom_restricted and expression.dow_restricted:
        return dom_match or dow_match
    return dom_match and dow_match


@lru_cache(maxsize=256)
def _time_values(expression: CronExpression) -> Tuple[int, ...]:
    values = []
    for hour in expression.hours:
        for minute in expression.minutes:
            for second in expression.seconds:
                values.append(hour * 3600 + minute * 60 + second)
    return tuple(sorted(values))




def _cron_to_python_weekday(dow: int) -> int:
    return (dow + 6) % 7


def _fast_day_matches(rule: _DayRule, month_days: int, day_number: int, first_cron_dow: int) -> bool:
    cron_dow = (first_cron_dow + day_number - 1) % 7
    if rule.dom_any:
        dom_match = True
    else:
        dom_match = day_number in rule.dom_values
        first_python = _cron_to_python_weekday(first_cron_dow)
        if not dom_match and rule.dom_last and day_number == month_days:
            dom_match = True
        if not dom_match and rule.dom_last_weekday:
            last_python = (first_python + month_days - 1) % 7
            weekend_backup = 0 if last_python < 5 else last_python - 4
            dom_match = day_number == month_days - weekend_backup
        if not dom_match and rule.dom_nearest_weekdays:
            for wanted in rule.dom_nearest_weekdays:
                if wanted > month_days:
                    continue
                wanted_python = (first_python + wanted - 1) % 7
                if wanted_python < 5:
                    nearest = wanted
                elif wanted_python == 5:
                    nearest = wanted + 2 if wanted == 1 else wanted - 1
                else:
                    nearest = wanted - 2 if wanted == month_days else wanted + 1
                if day_number == nearest:
                    dom_match = True
                    break
    if rule.dow_any:
        dow_match = True
    else:
        dow_match = cron_dow in rule.dow_values
        if not dow_match and rule.dow_last_values:
            last_cron = (first_cron_dow + month_days - 1) % 7
            for wanted in rule.dow_last_values:
                backup = (last_cron - wanted + 7) % 7
                if cron_dow == wanted and day_number == month_days - backup:
                    dow_match = True
                    break
        if not dow_match and rule.dow_nth_values:
            for wanted, nth in rule.dow_nth_values:
                first_occurrence = 1 + ((wanted - first_cron_dow) + 7) % 7
                nth_day = first_occurrence + (nth - 1) * 7
                if cron_dow == wanted and nth_day <= month_days and day_number == nth_day:
                    dow_match = True
                    break
    if rule.dom_restricted and rule.dow_restricted:
        return dom_match or dow_match
    return dom_match and dow_match


@lru_cache(maxsize=512)
def _calendar_facts_for_rule(rule: _DayRule) -> _CalendarFacts:
    if rule.reboot or not rule.months:
        return _CalendarFacts(0, None, False)
    if len(rule.months) == 12 and rule.dom_any and rule.dow_any:
        return _CalendarFacts(_GREGORIAN_CYCLE_DAYS, 1, True)
    first = None
    previous = None
    last = None
    count = 0
    minimum_gap = None
    adjacent = False
    for year in range(_CYCLE_START_YEAR, _CYCLE_END_YEAR + 1):
        for month in rule.months:
            month_days = calendar.monthrange(year, month)[1]
            first_day = date(year, month, 1)
            first_ordinal = first_day.toordinal()
            first_cron_dow = _cron_dow(first_day)
            for day_number in range(1, month_days + 1):
                if not _fast_day_matches(rule, month_days, day_number, first_cron_dow):
                    continue
                ordinal = first_ordinal + day_number - 1
                count += 1
                if first is None:
                    first = ordinal
                if previous is not None:
                    gap = ordinal - previous
                    if minimum_gap is None or gap < minimum_gap:
                        minimum_gap = gap
                    if gap == 1:
                        adjacent = True
                previous = ordinal
                last = ordinal
    if count and first is not None and last is not None:
        wrap_gap = first + _GREGORIAN_CYCLE_DAYS - last
        if minimum_gap is None or wrap_gap < minimum_gap:
            minimum_gap = wrap_gap
        if wrap_gap == 1:
            adjacent = True
    return _CalendarFacts(count, minimum_gap, adjacent)


def _calendar_facts(expression: CronExpression) -> _CalendarFacts:
    rule = _DayRule(
        expression.months,
        expression.dom_any,
        expression.dom_values,
        expression.dom_last,
        expression.dom_last_weekday,
        expression.dom_nearest_weekdays,
        expression.dow_any,
        expression.dow_values,
        expression.dow_last_values,
        expression.dow_nth_values,
        expression.reboot,
    )
    return _calendar_facts_for_rule(rule)


def _max_in_window(times: Tuple[int, ...], window_seconds: int, circular: bool) -> int:
    if not times:
        return 0
    if circular:
        extended = times + tuple(value + 86400 for value in times)
    else:
        extended = times
    best = 0
    size = len(times)
    for index in range(size):
        start = times[index]
        end = bisect_left(extended, start + window_seconds)
        count = end - index
        if count > best:
            best = count
    return best


def _frequency_for_expression(expression: CronExpression) -> FrequencyEstimate:
    if expression.reboot:
        return FrequencyEstimate(None, 0, 0, 0, 0, False)
    times = _time_values(expression)
    facts = _calendar_facts(expression)
    if not times or facts.valid_date_count == 0:
        return FrequencyEstimate(None, 0, 0, len(times), facts.valid_date_count, False)
    times_per_day = len(times)
    max_per_day = times_per_day
    max_per_hour = _max_in_window(times, 3600, facts.adjacent_valid_days)
    if times_per_day == 1:
        minimum_interval = facts.minimum_gap_days * 86400 if facts.minimum_gap_days is not None else None
    else:
        intra_minimum = None
        for index in range(1, times_per_day):
            gap = times[index] - times[index - 1]
            if intra_minimum is None or gap < intra_minimum:
                intra_minimum = gap
        if facts.adjacent_valid_days:
            circular_gap = times[0] + 86400 - times[-1]
            if intra_minimum is None or circular_gap < intra_minimum:
                intra_minimum = circular_gap
        minimum_interval = intra_minimum
    return FrequencyEstimate(
        minimum_interval,
        max_per_hour,
        max_per_day,
        times_per_day,
        facts.valid_date_count,
        True,
    )


def _enforce_expression_policy(expression: CronExpression, policy: CronPolicy) -> CronExpression:
    if expression.has_seconds and not policy.allow_seconds:
        raise CronCageError(CODE["SECONDS_FORBIDDEN"], "six field cron expressions with seconds are forbidden by policy")
    if expression.uses_quartz and not policy.allow_quartz:
        raise CronCageError(CODE["QUARTZ_FORBIDDEN"], "Quartz cron modifiers are forbidden by policy")
    if expression.reboot and not policy.allow_reboot:
        raise CronCageError(CODE["REBOOT_FORBIDDEN"], "@reboot is forbidden by policy")
    return expression


def _expression_from_input(expression: object, policy: Union[None, str, CronPolicy]) -> CronExpression:
    resolved = normalize_policy(policy)
    if isinstance(expression, CronExpression):
        return _enforce_expression_policy(expression, resolved)
    return parse_cron(expression, policy=resolved)


def estimate_frequency(expression: object, policy: Union[None, str, CronPolicy] = None) -> FrequencyEstimate:
    """Compute exact UTC frequency facts for a valid cron expression."""

    resolved = normalize_policy(policy)
    parsed = _expression_from_input(expression, resolved)
    return _frequency_for_expression(parsed)


def _validate_count(count: int, policy: CronPolicy) -> int:
    if type(count) is not int or count < 1 or count > policy.max_next_runs:
        raise CronCageError(CODE["INVALID_COUNT"], "count must be within the configured next run bound", field="count")
    return count


def _coerce_start(start: Optional[datetime]) -> datetime:
    if start is None:
        return datetime.now(UTC)
    if type(start) is not datetime:
        raise CronCageError(CODE["INVALID_START"], "start must be a datetime", field="start")
    if start.tzinfo is None or start.utcoffset() is None:
        return start.replace(tzinfo=UTC)
    return start.astimezone(UTC)


def _validate_horizon(horizon_days: Optional[int], policy: CronPolicy) -> int:
    if horizon_days is None:
        return policy.horizon_days
    if type(horizon_days) is not int or horizon_days < 1 or horizon_days > _GREGORIAN_CYCLE_DAYS:
        raise CronCageError(CODE["INVALID_INPUT"], "horizon_days must be a positive bounded integer", field="horizon_days")
    return horizon_days


def _load_timezone(name: str):
    if type(name) is not str or not name or len(name) > 128:
        raise CronCageError(CODE["INVALID_TIMEZONE"], "timezone must be a bounded IANA timezone name", field="timezone")
    if any(ord(character) < 0x21 or ord(character) > 0x7E for character in name):
        raise CronCageError(CODE["INVALID_TIMEZONE"], "timezone must contain printable ASCII only", field="timezone")
    if name.startswith("/") or name.endswith("/") or ".." in name or "//" in name:
        raise CronCageError(CODE["INVALID_TIMEZONE"], "timezone name is not a safe IANA key", field="timezone")
    upper = name.upper()
    if upper in ("UTC", "Z", "ETC/UTC"):
        return UTC
    try:
        from zoneinfo import ZoneInfo
    except Exception:
        raise CronCageError(CODE["TIMEZONE_UNAVAILABLE"], "zoneinfo support is unavailable", field="timezone")
    try:
        return ZoneInfo(name)
    except Exception:
        raise CronCageError(CODE["TIMEZONE_UNAVAILABLE"], "IANA timezone data is unavailable for the requested zone", field="timezone")


def _next_runs_utc(expression: CronExpression, start: datetime, count: int, horizon_days: int) -> Tuple[datetime, ...]:
    times = _time_values(expression)
    if not times:
        raise CronCageError(CODE["UNSUPPORTED_SCHEDULE"], "schedule has no periodic time values")
    results = []
    first_day = start.date()
    last_day = first_day + timedelta(days=horizon_days - 1)
    day = first_day
    first_day_seconds = start.hour * 3600 + start.minute * 60 + start.second
    while day <= last_day:
        if day_matches(expression, day):
            base = datetime.combine(day, datetime_time.min, tzinfo=UTC)
            index = bisect_right(times, first_day_seconds) if day == first_day else 0
            while index < len(times):
                candidate = base + timedelta(seconds=times[index])
                if candidate > start:
                    results.append(candidate)
                    if len(results) == count:
                        return tuple(results)
                index += 1
        day += timedelta(days=1)
    if results:
        return tuple(results)
    raise CronCageError(CODE["NO_RUN_IN_HORIZON"], "cron expression has no fire time inside the bounded horizon")


def _valid_local_instant(naive: datetime, timezone_object, fold: int) -> Optional[datetime]:
    aware = naive.replace(tzinfo=timezone_object, fold=fold)
    as_utc = aware.astimezone(UTC)
    roundtrip = as_utc.astimezone(timezone_object)
    if roundtrip.replace(tzinfo=None) != naive:
        return None
    return as_utc


def _iter_local_fold(expression: CronExpression, day: date, timezone_object, fold: int) -> Iterator[datetime]:
    base = datetime.combine(day, datetime_time.min)
    for value in _time_values(expression):
        naive = base + timedelta(seconds=value)
        valid = _valid_local_instant(naive, timezone_object, fold)
        if valid is not None:
            yield valid


def _next_runs_timezone(expression: CronExpression, start: datetime, count: int, horizon_days: int, timezone_object) -> Tuple[datetime, ...]:
    start_local = start.astimezone(timezone_object)
    first_day = start_local.date()
    last_day = first_day + timedelta(days=horizon_days - 1)
    day = first_day
    results = []
    while day <= last_day:
        if day_matches(expression, day):
            merged = heapq.merge(
                _iter_local_fold(expression, day, timezone_object, 0),
                _iter_local_fold(expression, day, timezone_object, 1),
            )
            previous = None
            for candidate in merged:
                if previous is not None and candidate == previous:
                    continue
                previous = candidate
                if candidate > start:
                    results.append(candidate)
                    if len(results) == count:
                        return tuple(results)
        day += timedelta(days=1)
    if results:
        return tuple(results)
    raise CronCageError(CODE["NO_RUN_IN_HORIZON"], "cron expression has no fire time inside the bounded horizon")


def next_runs(
    expression: object,
    count: int = 1,
    start: Optional[datetime] = None,
    *,
    policy: Union[None, str, CronPolicy] = None,
    timezone: str = "UTC",
    horizon_days: Optional[int] = None,
) -> Tuple[datetime, ...]:
    """Return up to ``count`` strictly future fire instants as UTC datetimes.

    The same expression, count, start instant, timezone, and horizon always
    produce the same result. Impossible or unreachable schedules raise a typed
    error after a bounded calendar scan rather than looping indefinitely.
    """

    resolved = normalize_policy(policy)
    parsed = _expression_from_input(expression, resolved)
    if parsed.reboot:
        raise CronCageError(CODE["UNSUPPORTED_SCHEDULE"], "@reboot is event driven and has no periodic next run")
    count = _validate_count(count, resolved)
    start_utc = _coerce_start(start)
    horizon = _validate_horizon(horizon_days, resolved)
    timezone_object = _load_timezone(timezone)
    if timezone_object is UTC:
        return _next_runs_utc(parsed, start_utc, count, horizon)
    return _next_runs_timezone(parsed, start_utc, count, horizon, timezone_object)


def _offset_at(timezone_object, instant: datetime):
    return instant.astimezone(timezone_object).utcoffset()


def _transition_instant(timezone_object, old_instant: datetime, new_instant: datetime):
    old_offset = _offset_at(timezone_object, old_instant)
    low = int(old_instant.timestamp())
    high = int(new_instant.timestamp())
    while high - low > 1:
        middle = (low + high) // 2
        middle_instant = datetime.fromtimestamp(middle, UTC)
        if _offset_at(timezone_object, middle_instant) == old_offset:
            low = middle
        else:
            high = middle
    return datetime.fromtimestamp(high, UTC)


def _seconds_since_midnight(value: datetime) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


def _interval_has_schedule_time(expression: CronExpression, start: datetime, end: datetime, times: Tuple[int, ...]) -> bool:
    if start >= end:
        return False
    current_day = start.date()
    final_day = (end - timedelta(seconds=1)).date()
    while current_day <= final_day:
        day_start = datetime.combine(current_day, datetime_time.min)
        day_end = day_start + timedelta(days=1)
        low = max(start, day_start)
        high = min(end, day_end)
        if low < high and day_matches(expression, current_day):
            low_seconds = int((low - day_start).total_seconds())
            high_seconds = int((high - day_start).total_seconds())
            if bisect_left(times, low_seconds) < bisect_left(times, high_seconds):
                return True
        current_day += timedelta(days=1)
    return False


def detect_dst_hazards(expression: object, timezone: str, start: Optional[datetime] = None, days: int = 370, policy: Union[None, str, CronPolicy] = None) -> Tuple[DstHazard, ...]:
    """Detect nonexistent or repeated civil time hazards near timezone transitions."""

    resolved = normalize_policy(policy)
    parsed = _expression_from_input(expression, resolved)
    if parsed.reboot:
        return tuple()
    if type(days) is not int or days < 1 or days > 370:
        raise CronCageError(CODE["INVALID_INPUT"], "DST scan days must be between one and 370", field="days")
    timezone_object = _load_timezone(timezone)
    if timezone_object is UTC:
        return tuple()
    start_utc = _coerce_start(start)
    end = start_utc + timedelta(days=days)
    times = _time_values(parsed)
    hazards = []
    previous_time = start_utc
    previous_offset = _offset_at(timezone_object, previous_time)
    cursor = start_utc
    step = timedelta(hours=6)
    points = []
    while cursor < end:
        cursor = min(cursor + step, end)
        points.append(cursor)
    for point in points:
        current_offset = _offset_at(timezone_object, point)
        if current_offset != previous_offset:
            transition = _transition_instant(timezone_object, previous_time, point)
            before_local = (transition - timedelta(seconds=1)).astimezone(timezone_object).replace(tzinfo=None)
            after_local = transition.astimezone(timezone_object).replace(tzinfo=None)
            boundary = before_local + timedelta(seconds=1)
            if after_local > boundary:
                if _interval_has_schedule_time(parsed, boundary, after_local, times):
                    hazards.append(DstHazard(CODE["DST_NONEXISTENT"], transition.isoformat()))
            elif after_local < boundary:
                if _interval_has_schedule_time(parsed, after_local, boundary, times):
                    hazards.append(DstHazard(CODE["DST_AMBIGUOUS"], transition.isoformat()))
        previous_time = point
        previous_offset = current_offset
    return tuple(hazards)
