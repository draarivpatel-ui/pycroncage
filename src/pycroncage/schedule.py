"""Deterministic cron calendar mathematics, frequency analysis, and next run calculation."""
from __future__ import annotations

import calendar
import heapq
from bisect import bisect_left, bisect_right
from collections import deque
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
_TIMEZONE_AUDIT_DAYS = 3650
_EXACT_TIMEZONE_EVENT_LIMIT = 200000
_TRANSITION_WINDOW_SECONDS = 172800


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


class _ObservedFrequency(NamedTuple):
    min_interval_seconds: Optional[int]
    max_runs_per_hour: int
    max_runs_per_day: int
    event_count: int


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
    """Evaluate Vixie day of month plus day of week semantics.

    The union rule applies only when both day fields are restricted. A field
    that starts with a star is unrestricted even when a step narrows it, and
    then the day match is an intersection of both fields.
    """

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
    first_python = _cron_to_python_weekday(first_cron_dow)
    dom_match = day_number in rule.dom_values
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
    dom_full = len(rule.dom_values) == 31
    dow_full = len(rule.dow_values) == 7
    if len(rule.months) == 12 and ((dom_full and dow_full) or (rule.dom_restricted and rule.dow_restricted and (dom_full or dow_full))):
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
    try:
        return start.astimezone(UTC)
    except (OverflowError, OSError, ValueError):
        raise CronCageError(CODE["INVALID_START"], "start cannot be represented inside the supported UTC datetime range", field="start")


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
    for character in name:
        if not (
            ("a" <= character <= "z")
            or ("A" <= character <= "Z")
            or ("0" <= character <= "9")
            or character in "/._+-"
        ):
            raise CronCageError(CODE["INVALID_TIMEZONE"], "timezone name contains characters outside the IANA key alphabet", field="timezone")
    if any(part in ("", ".", "..") for part in name.split("/")):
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
    first_ordinal = first_day.toordinal()
    last_ordinal = min(first_ordinal + horizon_days - 1, date.max.toordinal())
    first_day_seconds = start.hour * 3600 + start.minute * 60 + start.second
    for ordinal in range(first_ordinal, last_ordinal + 1):
        day = date.fromordinal(ordinal)
        if day_matches(expression, day):
            base = datetime.combine(day, datetime_time.min, tzinfo=UTC)
            index = bisect_right(times, first_day_seconds) if ordinal == first_ordinal else 0
            while index < len(times):
                candidate = base + timedelta(seconds=times[index])
                if candidate > start:
                    results.append(candidate)
                    if len(results) == count:
                        return tuple(results)
                index += 1
    if results:
        return tuple(results)
    raise CronCageError(CODE["NO_RUN_IN_HORIZON"], "cron expression has no fire time inside the bounded horizon")


def _valid_local_instant(naive: datetime, timezone_object, fold: int) -> Optional[datetime]:
    aware = naive.replace(tzinfo=timezone_object, fold=fold)
    try:
        as_utc = aware.astimezone(UTC)
        roundtrip = as_utc.astimezone(timezone_object)
    except (OverflowError, OSError, ValueError):
        return None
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


def _astimezone_bounded(value: datetime, timezone_object) -> datetime:
    try:
        return value.astimezone(timezone_object)
    except (OverflowError, OSError, ValueError):
        raise CronCageError(CODE["INVALID_START"], "datetime conversion exceeds the supported local datetime range", field="start")


def _iter_timezone_instants(expression: CronExpression, start: datetime, horizon_days: int, timezone_object) -> Iterator[datetime]:
    start_local = _astimezone_bounded(start, timezone_object)
    first_ordinal = start_local.date().toordinal()
    last_ordinal = min(first_ordinal + horizon_days - 1, date.max.toordinal())
    for ordinal in range(first_ordinal, last_ordinal + 1):
        day = date.fromordinal(ordinal)
        if not day_matches(expression, day):
            continue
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
                yield candidate


def _next_runs_timezone(expression: CronExpression, start: datetime, count: int, horizon_days: int, timezone_object) -> Tuple[datetime, ...]:
    results = []
    for candidate in _iter_timezone_instants(expression, start, horizon_days, timezone_object):
        results.append(candidate)
        if len(results) == count:
            return tuple(results)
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
    try:
        return instant.astimezone(timezone_object).utcoffset()
    except (OverflowError, OSError, ValueError):
        raise CronCageError(CODE["INVALID_INPUT"], "timezone conversion exceeds the supported datetime range", field="timezone")


def _transition_instant(timezone_object, old_instant: datetime, new_instant: datetime):
    # IANA transitions occur on whole seconds, independent of the scan start.
    old_instant = old_instant.replace(microsecond=0)
    new_instant = new_instant.replace(microsecond=0)
    old_offset = _offset_at(timezone_object, old_instant)
    span = int((new_instant - old_instant).total_seconds())
    if span <= 1:
        return new_instant
    low = 0
    high = span
    while high - low > 1:
        middle = (low + high) // 2
        middle_instant = old_instant + timedelta(seconds=middle)
        if _offset_at(timezone_object, middle_instant) == old_offset:
            low = middle
        else:
            high = middle
    return old_instant + timedelta(seconds=high)


def _safe_end_instant(start: datetime, days: int) -> datetime:
    maximum = datetime.max.replace(tzinfo=UTC)
    remaining = maximum - start
    span = timedelta(days=days)
    if span <= remaining:
        return start + span
    return maximum


def _enumerate_transitions(timezone_object, start: datetime, end: datetime) -> Tuple[datetime, ...]:
    if end <= start:
        return tuple()
    transitions = []
    step = timedelta(hours=6)
    previous_time = start
    previous_offset = _offset_at(timezone_object, previous_time)
    cursor = start
    while cursor < end:
        remaining = end - cursor
        increment = step if step <= remaining else remaining
        cursor = cursor + increment
        current_offset = _offset_at(timezone_object, cursor)
        if current_offset != previous_offset:
            transitions.append(_transition_instant(timezone_object, previous_time, cursor))
        previous_time = cursor
        previous_offset = current_offset
    return tuple(transitions)


def _measure_instant_stream(instants: Iterable[datetime], event_limit: Optional[int] = None) -> Optional[_ObservedFrequency]:
    hour_window = timedelta(seconds=3600)
    day_window = timedelta(seconds=86400)
    hour_events = deque()
    day_events = deque()
    previous = None
    minimum = None
    max_hour = 0
    max_day = 0
    count = 0
    for instant in instants:
        count += 1
        if event_limit is not None and count > event_limit:
            return None
        if previous is not None:
            gap = int((instant - previous).total_seconds())
            if minimum is None or gap < minimum:
                minimum = gap
        previous = instant
        while hour_events and instant - hour_events[0] >= hour_window:
            hour_events.popleft()
        while day_events and instant - day_events[0] >= day_window:
            day_events.popleft()
        hour_events.append(instant)
        day_events.append(instant)
        if len(hour_events) > max_hour:
            max_hour = len(hour_events)
        if len(day_events) > max_day:
            max_day = len(day_events)
    return _ObservedFrequency(minimum, max_hour, max_day, count)


def _scan_timezone_exact(expression: CronExpression, start: datetime, timezone_object) -> Optional[_ObservedFrequency]:
    instants = _iter_timezone_instants(expression, start, _TIMEZONE_AUDIT_DAYS, timezone_object)
    return _measure_instant_stream(instants, _EXACT_TIMEZONE_EVENT_LIMIT)


def _transition_window_events(expression: CronExpression, timezone_object, transition: datetime, start: datetime) -> Tuple[datetime, ...]:
    center_local = _astimezone_bounded(transition, timezone_object)
    center_ordinal = center_local.date().toordinal()
    first_ordinal = max(1, center_ordinal - 3)
    last_ordinal = min(date.max.toordinal(), center_ordinal + 3)
    events = set()
    for ordinal in range(first_ordinal, last_ordinal + 1):
        day = date.fromordinal(ordinal)
        if not day_matches(expression, day):
            continue
        for fold in (0, 1):
            for candidate in _iter_local_fold(expression, day, timezone_object, fold):
                if candidate > start and abs((candidate - transition).total_seconds()) <= _TRANSITION_WINDOW_SECONDS:
                    events.add(candidate)
    return tuple(sorted(events))


def _transition_offsets(expression: CronExpression, timezone_object, transition: datetime, start: datetime) -> Tuple[int, ...]:
    """Return fire times near a transition as seconds relative to it, sorted.

    The offset changes once in the window, so an instant before the transition is
    local time minus the old offset and any later one is local time minus the new
    offset. That avoids one timezone conversion for every scheduled second.
    """

    second = timedelta(seconds=1)
    window = timedelta(seconds=_TRANSITION_WINDOW_SECONDS)
    moment = transition.replace(microsecond=0)
    margin = window + timedelta(days=2)
    if moment - datetime.min.replace(tzinfo=UTC) <= margin or datetime.max.replace(tzinfo=UTC) - moment <= margin:
        simple = False
    else:
        old = _offset_at(timezone_object, moment - second)
        new = _offset_at(timezone_object, moment)
        quarter = timedelta(hours=6)
        simple = all(
            _offset_at(timezone_object, moment - second - quarter * step) == old and _offset_at(timezone_object, moment + quarter * step) == new
            for step in range(1, 13)
        )
    if not simple:
        events = _transition_window_events(expression, timezone_object, transition, start)
        return tuple(int((event - moment).total_seconds()) for event in events)
    naive = moment.replace(tzinfo=None)
    times = _time_values(expression)
    earliest = max(-_TRANSITION_WINDOW_SECONDS, int((start - moment) // second) + 1)
    center = (naive + new).toordinal()
    before = []
    after = []
    for ordinal in range(center - 3, center + 4):
        day = date.fromordinal(ordinal)
        if not day_matches(expression, day):
            continue
        midnight = datetime.combine(day, datetime_time.min) - naive
        shift = int((midnight - old).total_seconds())
        before.extend(shift + value for value in times[bisect_left(times, earliest - shift):bisect_left(times, -shift)])
        shift = int((midnight - new).total_seconds())
        after.extend(shift + value for value in times[bisect_left(times, max(0, earliest) - shift):bisect_left(times, _TRANSITION_WINDOW_SECONDS + 1 - shift)])
    return tuple(before + after)


def _scan_timezone_transitions(expression: CronExpression, start: datetime, timezone_object) -> _ObservedFrequency:
    end = _safe_end_instant(start, _TIMEZONE_AUDIT_DAYS)
    transitions = _enumerate_transitions(timezone_object, start, end)
    minimum = None
    highest = {3600: 0, 86400: 0}
    total = 0
    for transition in transitions:
        events = _transition_offsets(expression, timezone_object, transition, start)
        total += len(events)
        gap = min((right - left for left, right in zip(events, events[1:])), default=None)
        if gap is not None and (minimum is None or gap < minimum):
            minimum = gap
        for width in highest:
            for index in range(bisect_left(events, 1 - width), bisect_left(events, 1)):
                count = bisect_left(events, events[index] + width, index) - index
                if count > highest[width]:
                    highest[width] = count
    return _ObservedFrequency(minimum, highest[3600], highest[86400], total)


def _measure_timezone_frequency(expression: CronExpression, start: datetime, timezone_object) -> _ObservedFrequency:
    civil = _frequency_for_expression(expression)
    if not civil.reachable:
        return _ObservedFrequency(None, 0, 0, 0)
    minimum = civil.min_interval_seconds or 1
    projected = (_TIMEZONE_AUDIT_DAYS * 86400) // minimum + civil.times_per_day + 2
    if projected <= _EXACT_TIMEZONE_EVENT_LIMIT:
        exact = _scan_timezone_exact(expression, start, timezone_object)
        if exact is not None:
            return exact
    return _scan_timezone_transitions(expression, start, timezone_object)


def _seconds_since_midnight(value: datetime) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


def _interval_has_schedule_time(expression: CronExpression, start: datetime, end: datetime, times: Tuple[int, ...]) -> bool:
    if start >= end:
        return False
    first_ordinal = start.date().toordinal()
    final_ordinal = (end - timedelta(seconds=1)).date().toordinal()
    for ordinal in range(first_ordinal, final_ordinal + 1):
        current_day = date.fromordinal(ordinal)
        day_start = datetime.combine(current_day, datetime_time.min)
        low = max(start, day_start)
        high = end
        if ordinal < date.max.toordinal():
            next_day_start = datetime.combine(date.fromordinal(ordinal + 1), datetime_time.min)
            high = min(end, next_day_start)
        if low < high and day_matches(expression, current_day):
            low_seconds = int((low - day_start).total_seconds())
            high_seconds = int((high - day_start).total_seconds())
            if bisect_left(times, low_seconds) < bisect_left(times, high_seconds):
                return True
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
    end = _safe_end_instant(start_utc, days)
    times = _time_values(parsed)
    hazards = []
    for transition in _enumerate_transitions(timezone_object, start_utc, end):
        try:
            before_local = (transition - timedelta(seconds=1)).astimezone(timezone_object).replace(tzinfo=None)
            after_local = transition.astimezone(timezone_object).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            continue
        boundary = before_local + timedelta(seconds=1)
        if after_local > boundary:
            if _interval_has_schedule_time(parsed, boundary, after_local, times):
                hazards.append(DstHazard(CODE["DST_NONEXISTENT"], transition.isoformat()))
        elif after_local < boundary:
            if _interval_has_schedule_time(parsed, after_local, boundary, times):
                hazards.append(DstHazard(CODE["DST_AMBIGUOUS"], transition.isoformat()))
    return tuple(hazards)
