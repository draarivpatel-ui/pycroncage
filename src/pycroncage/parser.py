"""Strict linear cron parser and canonical normalizer.

The parser uses direct character scanning and bounded integer arithmetic only.
It intentionally does not use regular expressions, recursive descent, or any
backtracking matcher.
"""
from __future__ import annotations

from typing import Iterable, List, NamedTuple, Optional, Sequence, Tuple, Union

from ._input import coerce_expression
from .errors import CODE, CronCageError
from .model import CronExpression, CronPolicy
from .policy import normalize_policy

_MONTH_NAMES = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}

_DOW_NAMES = {
    "SUN": 0,
    "MON": 1,
    "TUE": 2,
    "WED": 3,
    "THU": 4,
    "FRI": 5,
    "SAT": 6,
}

_FIELD_SPECS = {
    "second": (0, 59, None),
    "minute": (0, 59, None),
    "hour": (0, 23, None),
    "dom": (1, 31, None),
    "month": (1, 12, _MONTH_NAMES),
    "dow": (0, 7, _DOW_NAMES),
}

_MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}

_ALLOWED_CHARACTERS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 @*,-/?#\t"
)
_INJECTION_CHARACTERS = frozenset("%;|`$&<>\\")


class _NormalField(NamedTuple):
    values: Tuple[int, ...]
    canonical: str


class _DayField(NamedTuple):
    any: bool
    values: Tuple[int, ...]
    last: bool
    last_weekday: bool
    nearest_weekdays: Tuple[int, ...]
    dow_last_values: Tuple[int, ...]
    dow_nth_values: Tuple[Tuple[int, int], ...]
    canonical: str
    features: Tuple[str, ...]


def _fail(code: str, detail: str, field: Optional[str] = None, offset: Optional[int] = None) -> CronCageError:
    return CronCageError(code, detail, field=field, offset=offset)


def _scan_characters(text: str) -> None:
    if not text:
        raise _fail(CODE["EMPTY_FIELD"], "cron expression is empty")
    if text[0] in (" ", "\t") or text[-1] in (" ", "\t"):
        raise _fail(CODE["INVALID_INPUT"], "leading or trailing whitespace is not accepted")
    equals_at = text.find("=")
    if equals_at >= 0:
        raise _fail(CODE["ENVIRONMENT_INJECTION"], "cron expression contains crontab environment assignment syntax", offset=equals_at)
    for index, character in enumerate(text):
        if character in _INJECTION_CHARACTERS:
            raise _fail(CODE["COMMAND_INJECTION"], "cron expression contains shell or crontab command syntax", offset=index)
        if character not in _ALLOWED_CHARACTERS:
            raise _fail(CODE["INVALID_CHARACTER"], "cron expression contains a character outside the strict grammar", offset=index)


def _split_fields(text: str) -> Tuple[Tuple[str, ...], Tuple[int, ...]]:
    fields: List[str] = []
    offsets: List[int] = []
    index = 0
    size = len(text)
    while index < size:
        while index < size and text[index] in (" ", "\t"):
            index += 1
        if index >= size:
            break
        start = index
        while index < size and text[index] not in (" ", "\t"):
            index += 1
        fields.append(text[start:index])
        offsets.append(start)
    return tuple(fields), tuple(offsets)


def _is_ascii_digits(text: str) -> bool:
    return bool(text) and all("0" <= character <= "9" for character in text)


def _is_ascii_alpha(text: str) -> bool:
    return bool(text) and all(
        ("a" <= character <= "z") or ("A" <= character <= "Z") for character in text
    )


def _atom_value(token: str, field: str, offset: int, normalize_dow: bool = True) -> int:
    minimum, maximum, names = _FIELD_SPECS[field]
    value = None
    if names is not None and len(token) == 3 and _is_ascii_alpha(token):
        value = names.get(token.upper())
    elif _is_ascii_digits(token):
        if len(token) > 10:
            raise _fail(CODE["INVALID_VALUE"], field + " number is too large", field, offset)
        value = int(token, 10)
    if value is None:
        raise _fail(CODE["INVALID_VALUE"], field + " value is not a valid number or name", field, offset)
    if value < minimum or value > maximum:
        raise _fail(CODE["INVALID_VALUE"], field + " value is outside its allowed range", field, offset)
    if field == "dow" and normalize_dow and value == 7:
        return 0
    return value


def _parse_step(step_text: str, span: int, field: str, offset: int) -> int:
    if not _is_ascii_digits(step_text) or len(step_text) > 4:
        raise _fail(CODE["INVALID_STEP"], field + " step is not a bounded decimal integer", field, offset)
    step = int(step_text, 10)
    if step == 0:
        raise _fail(CODE["INVALID_STEP"], field + " step zero is forbidden", field, offset)
    if step > span:
        raise _fail(CODE["INVALID_STEP"], field + " step exceeds the selected field span", field, offset)
    return step


def _render_values(values: Sequence[int], field: str) -> str:
    ordered = tuple(sorted(values))
    minimum, maximum, _names = _FIELD_SPECS[field]
    full_maximum = 6 if field == "dow" else maximum
    full = tuple(range(minimum, full_maximum + 1))
    if ordered == full:
        return "*"
    pieces: List[str] = []
    index = 0
    size = len(ordered)
    while index < size:
        start = ordered[index]
        end = start
        index += 1
        while index < size and ordered[index] == end + 1:
            end = ordered[index]
            index += 1
        if end >= start + 2:
            pieces.append(str(start) + "-" + str(end))
        elif end == start + 1:
            pieces.append(str(start))
            pieces.append(str(end))
        else:
            pieces.append(str(start))
    return ",".join(pieces)


def _parse_normal_field(text: str, field: str, policy: CronPolicy, offset: int) -> _NormalField:
    if not text:
        raise _fail(CODE["EMPTY_FIELD"], field + " field is empty", field, offset)
    if len(text) > policy.max_field_length:
        raise _fail(CODE["FIELD_TOO_LONG"], field + " field exceeds the configured length bound", field, offset)
    items = text.split(",")
    if len(items) > policy.max_list_items:
        raise _fail(CODE["LIST_TOO_LONG"], field + " list exceeds the configured item bound", field, offset)
    minimum, maximum, _names = _FIELD_SPECS[field]
    wildcard_maximum = 6 if field == "dow" else maximum
    seen = set()
    search_from = 0
    for item_index, item in enumerate(items):
        found_at = text.find(item, search_from) if item else search_from
        item_offset = offset + found_at
        search_from = found_at + len(item) + 1
        if not item:
            raise _fail(CODE["EMPTY_FIELD"], field + " list contains an empty item", field, item_offset)
        slash_parts = item.split("/")
        if len(slash_parts) > 2 or any(part == "" for part in slash_parts):
            raise _fail(CODE["INVALID_STEP"], field + " step syntax is malformed", field, item_offset)
        base = slash_parts[0]
        has_step = len(slash_parts) == 2
        if base == "*":
            raw_start = minimum
            raw_end = wildcard_maximum
            raw_values = list(range(raw_start, raw_end + 1))
        elif "-" in base:
            range_parts = base.split("-")
            if len(range_parts) != 2 or not range_parts[0] or not range_parts[1]:
                raise _fail(CODE["INVALID_RANGE"], field + " range syntax is malformed", field, item_offset)
            dash = base.find("-")
            raw_start = _atom_value(range_parts[0], field, item_offset, normalize_dow=False)
            raw_end = _atom_value(range_parts[1], field, item_offset + dash + 1, normalize_dow=False)
            if raw_start > raw_end:
                if not policy.allow_wraparound_ranges:
                    raise _fail(CODE["INVALID_RANGE"], field + " reverse or wraparound ranges are forbidden", field, item_offset)
                raw_values = list(range(raw_start, wildcard_maximum + 1)) + list(range(minimum, raw_end + 1))
            else:
                raw_values = list(range(raw_start, raw_end + 1))
        else:
            if has_step:
                raise _fail(CODE["INVALID_STEP"], field + " step syntax requires a wildcard or range base", field, item_offset)
            raw_values = [_atom_value(base, field, item_offset, normalize_dow=False)]

        step = 1
        if has_step:
            if raw_start <= raw_end:
                span = raw_end - raw_start + 1
            else:
                span = (wildcard_maximum - raw_start + 1) + (raw_end - minimum + 1)
            step = _parse_step(slash_parts[1], span, field, item_offset + len(base) + 1)

        if base != "*" and "-" not in base:
            values = raw_values
        else:
            values = raw_values[::step]
        for raw_value in values:
            value = 0 if field == "dow" and raw_value == 7 else raw_value
            if value in seen:
                raise _fail(CODE["DUPLICATE_LIST_ITEM"], field + " list contains duplicate or overlapping values", field, item_offset)
            seen.add(value)
    ordered = tuple(sorted(seen))
    return _NormalField(ordered, _render_values(ordered, field))


def _quartz_marker_present(text: str, field: str) -> bool:
    if field not in ("dom", "dow"):
        return False
    upper = text.upper()
    if "?" in upper or "#" in upper:
        return True
    if field == "dom" and ("L" in upper or "W" in upper):
        return True
    if field == "dow" and "L" in upper:
        return True
    return False


def _parse_quartz_dow_base(token: str, field: str, offset: int) -> int:
    return _atom_value(token, field, offset, normalize_dow=True)


def _parse_quartz_field(text: str, field: str, policy: CronPolicy, offset: int) -> _DayField:
    if len(text) > policy.max_field_length:
        raise _fail(CODE["FIELD_TOO_LONG"], field + " field exceeds the configured length bound", field, offset)
    upper = text.upper()
    if not policy.allow_quartz:
        raise _fail(CODE["QUARTZ_FORBIDDEN"], "Quartz cron modifiers are forbidden by policy", field, offset)
    if "," in upper or "/" in upper or "-" in upper:
        raise _fail(CODE["INVALID_FIELD"], "Quartz modifiers cannot be mixed into lists, steps, or ranges", field, offset)
    if upper == "?":
        q_minimum, q_maximum, _q_names = _FIELD_SPECS[field]
        q_full_maximum = 6 if field == "dow" else q_maximum
        q_values = tuple(range(q_minimum, q_full_maximum + 1))
        return _DayField(True, q_values, False, False, tuple(), tuple(), tuple(), "*", ("question",))
    if field == "dom":
        if upper == "L":
            return _DayField(False, tuple(), True, False, tuple(), tuple(), tuple(), "L", ("last-dom",))
        if upper == "LW":
            return _DayField(False, tuple(), False, True, tuple(), tuple(), tuple(), "LW", ("last-weekday-dom",))
        if upper.endswith("W") and len(upper) > 1:
            day_text = upper[:-1]
            day = _atom_value(day_text, "dom", offset)
            return _DayField(False, tuple(), False, False, (day,), tuple(), tuple(), str(day) + "W", ("nearest-weekday-dom",))
    if field == "dow":
        if "#" in upper:
            parts = upper.split("#")
            if len(parts) != 2 or not parts[0] or not parts[1]:
                raise _fail(CODE["INVALID_FIELD"], "nth weekday modifier is malformed", field, offset)
            dow = _parse_quartz_dow_base(parts[0], "dow", offset)
            if not _is_ascii_digits(parts[1]) or len(parts[1]) != 1:
                raise _fail(CODE["INVALID_FIELD"], "nth weekday ordinal must be one digit from one through five", field, offset)
            nth = int(parts[1], 10)
            if nth < 1 or nth > 5:
                raise _fail(CODE["INVALID_FIELD"], "nth weekday ordinal must be one through five", field, offset)
            return _DayField(False, tuple(), False, False, tuple(), tuple(), ((dow, nth),), str(dow) + "#" + str(nth), ("nth-dow",))
        if upper.endswith("L") and len(upper) > 1:
            dow = _parse_quartz_dow_base(upper[:-1], "dow", offset)
            return _DayField(False, tuple(), False, False, tuple(), (dow,), tuple(), str(dow) + "L", ("last-dow",))
    raise _fail(CODE["INVALID_FIELD"], "unsupported or ambiguous Quartz modifier placement", field, offset)


def _parse_day_field(text: str, field: str, policy: CronPolicy, offset: int) -> _DayField:
    if _quartz_marker_present(text, field):
        return _parse_quartz_field(text, field, policy, offset)
    normal = _parse_normal_field(text, field, policy, offset)
    minimum, maximum, _names = _FIELD_SPECS[field]
    full_maximum = 6 if field == "dow" else maximum
    full_range = tuple(range(minimum, full_maximum + 1))
    is_any = normal.values == full_range
    canonical = normal.canonical
    # Vixie cron decides the day of month and day of week union from the first
    # field character, so the canonical form must preserve whether the field
    # started with '*': a stepped star field keeps its step form and a full
    # range written without a star keeps its restricted shape.
    if text[0] == "*":
        if is_any:
            canonical = "*"
        else:
            first_item = text.split(",")[0]
            step = int(first_item.split("/", 1)[1], 10)
            star_values = set(full_range[::step])
            extras = [value for value in normal.values if value not in star_values]
            canonical = "*/" + str(step)
            if extras:
                canonical += "," + _render_values(extras, field)
    elif is_any:
        canonical = "1-31" if field == "dom" else "0-6"
    return _DayField(is_any, normal.values, False, False, tuple(), tuple(), tuple(), canonical, tuple())


def _empty_reboot(original: str) -> CronExpression:
    return CronExpression(
        original=original,
        normalized="@reboot",
        field_count=0,
        has_seconds=False,
        macro="@reboot",
        reboot=True,
        seconds=tuple(),
        minutes=tuple(),
        hours=tuple(),
        months=tuple(),
        dom_any=True,
        dom_values=tuple(),
        dom_last=False,
        dom_last_weekday=False,
        dom_nearest_weekdays=tuple(),
        dow_any=True,
        dow_values=tuple(),
        dow_last_values=tuple(),
        dow_nth_values=tuple(),
        quartz_features=tuple(),
    )


def _parse_field_list(
    original: str,
    fields: Sequence[str],
    offsets: Sequence[int],
    has_seconds: bool,
    macro: Optional[str],
    policy: CronPolicy,
) -> CronExpression:
    order = ("second", "minute", "hour", "dom", "month", "dow") if has_seconds else ("minute", "hour", "dom", "month", "dow")
    normal_values = {}
    canonical = {}
    day_fields = {}
    quartz_features: List[str] = []
    for name, text, field_offset in zip(order, fields, offsets):
        if name in ("dom", "dow"):
            parsed_day = _parse_day_field(text, name, policy, field_offset)
            day_fields[name] = parsed_day
            canonical[name] = parsed_day.canonical
            for feature in parsed_day.features:
                if feature not in quartz_features:
                    quartz_features.append(feature)
        else:
            parsed = _parse_normal_field(text, name, policy, field_offset)
            normal_values[name] = parsed.values
            canonical[name] = parsed.canonical
    # Vixie cron looks at the first character of each day field: any field that
    # starts with '*' (or the Quartz '?' wildcard) is unrestricted for the day of
    # month and day of week union even when a step narrows its values, while
    # "1-31" stays restricted although it covers every day. Because of that
    # "0 0 1-31 * 1" fires daily but "0 0 */2 * 1" only fires on matching days
    # that are also Mondays.
    texts = dict(zip(order, fields))
    for name in ("dom", "dow"):
        day_fields[name] = day_fields[name]._replace(any=texts[name][0] in "*?")
    # A full coverage field written without a star, such as "1-31", can still
    # collapse to '*' in the canonical form when the other day field is itself
    # unrestricted: the intersection rule then applies either way, so the
    # restricted shape no longer changes the meaning.
    dom_field = day_fields["dom"]
    dow_field = day_fields["dow"]
    if dom_field.canonical == "1-31" and (dow_field.any or len(dow_field.values) == 7):
        day_fields["dom"] = dom_field._replace(canonical="*")
    if dow_field.canonical == "0-6" and (dom_field.any or len(dom_field.values) == 31):
        day_fields["dow"] = dow_field._replace(canonical="*")
    canonical["dom"] = day_fields["dom"].canonical
    canonical["dow"] = day_fields["dow"].canonical
    canonical_fields = [canonical[name] for name in order]
    normalized = " ".join(canonical_fields)
    seconds = normal_values.get("second", (0,))
    return CronExpression(
        original=original,
        normalized=normalized,
        field_count=len(order),
        has_seconds=has_seconds,
        macro=macro,
        reboot=False,
        seconds=seconds,
        minutes=normal_values["minute"],
        hours=normal_values["hour"],
        months=normal_values["month"],
        dom_any=day_fields["dom"].any,
        dom_values=day_fields["dom"].values,
        dom_last=day_fields["dom"].last,
        dom_last_weekday=day_fields["dom"].last_weekday,
        dom_nearest_weekdays=day_fields["dom"].nearest_weekdays,
        dow_any=day_fields["dow"].any,
        dow_values=day_fields["dow"].values,
        dow_last_values=day_fields["dow"].dow_last_values,
        dow_nth_values=day_fields["dow"].dow_nth_values,
        quartz_features=tuple(quartz_features),
    )


def _policy_with_overrides(
    policy: Union[None, str, CronPolicy],
    allow_seconds: Optional[bool],
    allow_quartz: Optional[bool],
    allow_reboot: Optional[bool],
    allow_wraparound_ranges: Optional[bool],
) -> CronPolicy:
    resolved = normalize_policy(policy)
    changes = {}
    for name, value in (
        ("allow_seconds", allow_seconds),
        ("allow_quartz", allow_quartz),
        ("allow_reboot", allow_reboot),
        ("allow_wraparound_ranges", allow_wraparound_ranges),
    ):
        if value is not None:
            if type(value) is not bool:
                raise _fail(CODE["INVALID_POLICY"], name + " override must be a boolean", name)
            changes[name] = value
    if changes:
        resolved = resolved.replace(**changes)
    return resolved


def parse_cron(
    expression: object,
    policy: Union[None, str, CronPolicy] = None,
    *,
    allow_seconds: Optional[bool] = None,
    allow_quartz: Optional[bool] = None,
    allow_reboot: Optional[bool] = None,
    allow_wraparound_ranges: Optional[bool] = None,
) -> CronExpression:
    """Parse a cron expression into an immutable canonical representation.

    Five fields are interpreted as minute, hour, day of month, month, and day
    of week. Six fields are accepted only when seconds are enabled and are
    interpreted as second, minute, hour, day of month, month, and day of week.
    """

    resolved = _policy_with_overrides(policy, allow_seconds, allow_quartz, allow_reboot, allow_wraparound_ranges)
    text = coerce_expression(expression, resolved.max_expression_length)
    _scan_characters(text)
    fields, offsets = _split_fields(text)
    if text.startswith("@"):
        if len(fields) != 1:
            raise _fail(CODE["TRAILING_COMMAND"], "macro cron expressions cannot carry trailing commands", offset=offsets[1] if len(offsets) > 1 else len(text))
        macro = text.lower()
        if macro == "@reboot":
            if not resolved.allow_reboot:
                raise _fail(CODE["REBOOT_FORBIDDEN"], "@reboot is forbidden by policy", offset=0)
            return _empty_reboot(text)
        expansion = _MACROS.get(macro)
        if expansion is None:
            raise _fail(CODE["INVALID_MACRO"], "unsupported cron macro", offset=0)
        macro_fields, macro_offsets = _split_fields(expansion)
        return _parse_field_list(text, macro_fields, macro_offsets, False, macro, resolved)

    if len(fields) == 5:
        return _parse_field_list(text, fields, offsets, False, None, resolved)
    if len(fields) == 6:
        if not resolved.allow_seconds:
            raise _fail(CODE["SECONDS_FORBIDDEN"], "six field cron expressions with seconds are forbidden by policy", offset=0)
        return _parse_field_list(text, fields, offsets, True, None, resolved)
    if len(fields) > 6:
        raise _fail(CODE["TRAILING_COMMAND"], "cron expression contains trailing fields or a shell command", offset=offsets[6])
    raise _fail(CODE["FIELD_COUNT"], "cron expression must contain five fields, or six fields when seconds are enabled", offset=len(text))


def normalize_cron(
    expression: object,
    policy: Union[None, str, CronPolicy] = None,
    **overrides: bool,
) -> str:
    """Return the canonical numeric form of a syntactically valid expression."""

    return parse_cron(expression, policy=policy, **overrides).normalized
