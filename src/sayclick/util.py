"""Small shared helpers."""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso() -> str:
    """Current UTC time as an ISO-8601 string with a trailing ``Z``."""

    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def contains_surrogate(text: str) -> bool:
    """True when ``text`` contains a lone/unpaired UTF-16 surrogate code point.

    Well-formed text (including emoji outside the BMP) encodes cleanly as UTF-8;
    lone surrogates from JSON escapes cannot be written to UTF-8 outputs.
    """

    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False
