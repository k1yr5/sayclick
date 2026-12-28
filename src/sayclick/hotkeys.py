"""Kill-switch key names shared by config, safety, and the executor."""

from __future__ import annotations

import re

SUPPORTED_KILL_KEYS: tuple[str, ...] = (
    "esc",
    "f1",
    "f2",
    "f3",
    "f4",
    "f5",
    "f6",
    "f7",
    "f8",
    "f9",
    "f10",
    "f11",
    "f12",
    "pause",
    "scroll_lock",
    "insert",
    "home",
    "end",
    "page_up",
    "page_down",
)

_ALIASES = {
    "escape": "esc",
    "scrlk": "scroll_lock",
    "scrolllock": "scroll_lock",
    "prtsc": "pause",
    "prt_sc": "pause",
    "pgup": "page_up",
    "pgdn": "page_down",
    # Aliases are looked up after separators become underscores, so the
    # hyphen/space spellings of the short aliases need their own entries.
    "pg_up": "page_up",
    "pg_dn": "page_down",
    "pg_down": "page_down",
    # Compact single-word spellings match the key tokens the executor accepts
    # (parse_key_combo("pageup") / ("pagedown")) and the "scrolllock" alias above.
    "pageup": "page_up",
    "pagedown": "page_down",
}

# Windows virtual-key codes for the ctypes polling kill switch.
WINDOWS_VK: dict[str, int] = {
    "esc": 0x1B,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
    "pause": 0x13,
    "scroll_lock": 0x91,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "page_up": 0x21,
    "page_down": 0x22,
}

# Attribute names on pynput.keyboard.Key.
PYNPUT_KEY_NAMES: dict[str, str] = {
    "esc": "esc",
    "f1": "f1",
    "f2": "f2",
    "f3": "f3",
    "f4": "f4",
    "f5": "f5",
    "f6": "f6",
    "f7": "f7",
    "f8": "f8",
    "f9": "f9",
    "f10": "f10",
    "f11": "f11",
    "f12": "f12",
    "pause": "pause",
    "scroll_lock": "scroll_lock",
    "insert": "insert",
    "home": "home",
    "end": "end",
    "page_up": "page_up",
    "page_down": "page_down",
}


def normalize_kill_key(value: str) -> str:
    """Normalize a user-provided kill-switch key name.

    Raises ``ValueError`` when the key is not supported.
    """

    if not isinstance(value, str):
        raise ValueError("kill switch hotkey must be a string")
    key = re.sub(r"[\s_-]+", "_", value.strip().lower()).strip("_")
    key = _ALIASES.get(key, key)
    if key not in SUPPORTED_KILL_KEYS:
        allowed = ", ".join(SUPPORTED_KILL_KEYS)
        raise ValueError(f"unsupported kill switch hotkey {value!r}; choose one of: {allowed}")
    return key
