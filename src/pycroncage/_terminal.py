"""Terminal safe text neutralization for command line output."""
from __future__ import annotations

import unicodedata


def neutralize_terminal(value: object) -> str:
    """Escape terminal control, Unicode format control, and line separator codepoints."""

    text = str(value)
    output = []
    for character in text:
        codepoint = ord(character)
        unsafe = (
            codepoint < 0x20
            or 0x7F <= codepoint <= 0x9F
            or unicodedata.category(character) == "Cf"
            or codepoint in (0x2028, 0x2029)
        )
        if not unsafe:
            output.append(character)
        elif codepoint <= 0xFF:
            output.append("\\x{:02x}".format(codepoint))
        elif codepoint <= 0xFFFF:
            output.append("\\u{:04x}".format(codepoint))
        else:
            output.append("\\U{:08x}".format(codepoint))
    return "".join(output)
