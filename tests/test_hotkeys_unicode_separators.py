"""Unicode-separator edge cases for kill-switch hotkey normalization."""

from __future__ import annotations

import pytest

from sayclick.hotkeys import normalize_kill_key

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("page\u00a0up", "page_up"),
        ("\u3000ESC\u3000", "esc"),
        ("scroll\u2003lock", "scroll_lock"),
        ("pg\u2009up", "page_up"),
        ("PAGE\u202fDOWN", "page_down"),
        ("f11\u2002", "f11"),
        ("page\x0cup", "page_up"),
    ],
)
def test_normalize_kill_key_treats_unicode_whitespace_as_a_separator(raw: str, expected: str) -> None:
    assert normalize_kill_key(raw) == expected

@pytest.mark.parametrize("raw", ["page\u200bup", "esc\ufeff", "scroll\u2060lock"])
def test_normalize_kill_key_rejects_zero_width_and_bom_characters(raw: str) -> None:
    # Zero-width space, BOM, and word joiner are not whitespace, so they must
    # not silently turn an unsupported name into a supported hotkey.
    with pytest.raises(ValueError, match="unsupported kill switch hotkey"):
        normalize_kill_key(raw)
