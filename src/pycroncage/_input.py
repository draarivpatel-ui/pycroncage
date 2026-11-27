"""Bounded input coercion for text and contiguous byte oriented objects."""
from __future__ import annotations

import unicodedata
from typing import Tuple

from .errors import CODE, CronCageError

_BIDI_CONTROLS = frozenset({
    0x202A,
    0x202B,
    0x202C,
    0x202D,
    0x202E,
    0x2066,
    0x2067,
    0x2068,
    0x2069,
})


def _utf8_length(text: str) -> int:
    total = 0
    for character in text:
        codepoint = ord(character)
        if codepoint < 0x80:
            total += 1
        elif codepoint < 0x800:
            total += 2
        elif codepoint < 0x10000:
            total += 3
        else:
            total += 4
    return total


def _validate_unicode(text: str) -> None:
    for index, character in enumerate(text):
        codepoint = ord(character)
        if 0xD800 <= codepoint <= 0xDFFF:
            raise CronCageError(CODE["UNPAIRED_SURROGATE"], "input contains an unpaired UTF-16 surrogate", offset=index)
        if (codepoint < 0x20 and character != "\t") or 0x7F <= codepoint <= 0x9F:
            raise CronCageError(CODE["CONTROL_CHARACTER"], "input contains a control character", offset=index)
        category = unicodedata.category(character)
        if category == "Cf" or codepoint in _BIDI_CONTROLS:
            raise CronCageError(CODE["INVALID_UNICODE"], "input contains a Unicode format control", offset=index)
        if character.isspace() and character not in (" ", "\t"):
            raise CronCageError(CODE["INVALID_UNICODE"], "input contains non-ASCII whitespace", offset=index)


def _validate_decoded_text(text: str, max_expression_length: int) -> str:
    if len(text) > max_expression_length or _utf8_length(text) > max_expression_length:
        raise CronCageError(CODE["EXPRESSION_TOO_LONG"], "cron expression exceeds the configured length bound")
    _validate_unicode(text)
    return text


def coerce_expression(value: object, max_expression_length: int) -> str:
    """Coerce a string or bytes-like object with strict pre-copy bounds.

    For memoryview input the format, dimensionality, contiguity, and byte size
    are inspected before any copy is made. Decoding is always strict UTF-8.
    """

    if type(value) is str:
        return _validate_decoded_text(value, max_expression_length)

    raw = None
    if type(value) in (bytes, bytearray):
        if len(value) > max_expression_length:
            raise CronCageError(CODE["EXPRESSION_TOO_LONG"], "cron expression bytes exceed the configured length bound")
        raw = bytes(value)
    elif type(value) is memoryview:
        view = value
        try:
            contiguous = view.contiguous
            byte_count = view.nbytes
            item_format = view.format
            dimensions = view.ndim
        except ValueError:
            raise CronCageError(CODE["INPUT_RELEASED"], "input memoryview has been released")
        if dimensions != 1:
            raise CronCageError(CODE["INVALID_INPUT"], "input memoryview must be one dimensional")
        if item_format not in ("B", "b", "c"):
            raise CronCageError(CODE["INVALID_INPUT"], "input memoryview must have a byte format")
        if not contiguous:
            raise CronCageError(CODE["INVALID_INPUT"], "input memoryview must be contiguous")
        if byte_count > max_expression_length:
            raise CronCageError(CODE["EXPRESSION_TOO_LONG"], "cron expression bytes exceed the configured length bound")
        try:
            raw = view.tobytes()
        except ValueError:
            raise CronCageError(CODE["INPUT_RELEASED"], "input memoryview has been released")
    else:
        raise CronCageError(CODE["INVALID_INPUT"], "cron expression must be str, bytes, bytearray, or memoryview")

    try:
        text = raw.decode("utf-8", "strict")
    except UnicodeDecodeError as exc:
        raise CronCageError(CODE["INVALID_UTF8"], "cron expression is not strict UTF-8", offset=exc.start)
    return _validate_decoded_text(text, max_expression_length)
