"""Tests for kill-switch hotkey normalization and key-table invariants."""

from __future__ import annotations

import pytest

from sayclick.hotkeys import (
    PYNPUT_KEY_NAMES,
    SUPPORTED_KILL_KEYS,
    WINDOWS_VK,
    normalize_kill_key,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("esc", "esc"),
        ("  ESC  ", "esc"),
        ("Escape", "esc"),
        ("F12", "f12"),
        ("scroll-lock", "scroll_lock"),
        ("ScrLk", "scroll_lock"),
        ("scroll lock", "scroll_lock"),
        ("Page Up", "page_up"),
        ("page  up", "page_up"),
        ("page\tup", "page_up"),
        ("Page - Up", "page_up"),
        ("  scroll__lock  ", "scroll_lock"),
        ("pgup", "page_up"),
        ("PgDn", "page_down"),
        ("prtsc", "pause"),
        ("prt sc", "pause"),
        ("PRT-SC", "pause"),
        ("_esc_", "esc"),
        ("--F5--", "f5"),
        ("  _pgup_  ", "page_up"),
        ("_-scroll-lock-_", "scroll_lock"),
    ],
)
def test_normalize_kill_key_accepts_aliases_and_case(raw: str, expected: str) -> None:
    assert normalize_kill_key(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "ctrl+q", "enter", "esc,esc", "f13"])
def test_normalize_kill_key_rejects_unsupported_names(raw: str) -> None:
    with pytest.raises(ValueError, match="unsupported kill switch hotkey"):
        normalize_kill_key(raw)


@pytest.mark.parametrize("raw", [None, 27, b"esc", ["esc"]])
def test_normalize_kill_key_rejects_non_strings(raw: object) -> None:
    with pytest.raises(ValueError, match="must be a string"):
        normalize_kill_key(raw)  # type: ignore[arg-type]


def test_normalize_kill_key_error_includes_original_value_and_all_choices() -> None:
    with pytest.raises(ValueError) as exc_info:
        normalize_kill_key("Ctrl+Q")
    message = str(exc_info.value)
    assert "'Ctrl+Q'" in message
    for key in SUPPORTED_KILL_KEYS:
        assert key in message


def test_key_tables_cover_every_supported_kill_key() -> None:
    supported = set(SUPPORTED_KILL_KEYS)
    assert len(SUPPORTED_KILL_KEYS) == len(supported)
    assert set(WINDOWS_VK) == supported
    assert set(PYNPUT_KEY_NAMES) == supported
    assert len(set(WINDOWS_VK.values())) == len(WINDOWS_VK)


def test_every_supported_key_round_trips_through_uppercase_and_separators() -> None:
    for key in SUPPORTED_KILL_KEYS:
        decorated = " _- " + key.upper().replace("_", " - ") + " -_ "
        assert normalize_kill_key(key) == key
        assert normalize_kill_key(decorated) == key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ESC", "esc"),
        ("eScApE", "esc"),
        ("SCROLLLOCK", "scroll_lock"),
        ("Scroll_Lock", "scroll_lock"),
        ("PRTSC", "pause"),
        ("PrTsC", "pause"),
        ("PGUP", "page_up"),
        ("PGDN", "page_down"),
        ("pg-up", "page_up"),
        ("pg up", "page_up"),
        ("PG_UP", "page_up"),
        ("pg-dn", "page_down"),
        ("Pg Down", "page_down"),
        ("pageup", "page_up"),
        ("PageUp", "page_up"),
        ("pagedown", "page_down"),
        ("PageDown", "page_down"),
    ],
)
def test_alias_lookup_is_case_insensitive(raw: str, expected: str) -> None:
    assert normalize_kill_key(raw) == expected
