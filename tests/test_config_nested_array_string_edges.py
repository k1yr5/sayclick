"""Fallback TOML parser: unterminated strings inside nested inline arrays."""

from __future__ import annotations

import pytest

from sayclick.config import ConfigError, parse_toml_text

def test_fallback_rejects_unterminated_string_in_nested_inline_array() -> None:
    # The outer inline array looks closed, but the nested array's string is
    # still open so the trailing brackets belong to the string. The bracket
    # scan reports the unterminated string before array parsing begins.
    with pytest.raises(ConfigError, match=r"^<config>:1: invalid string \(unterminated string\)$"):
        parse_toml_text('x = [["a]]\n', force_fallback=True)

def test_fallback_accepts_nested_inline_arrays_with_brackets_in_strings() -> None:
    text = 'x = [["a]b", "c"], ["d"]]\n'
    assert parse_toml_text(text, force_fallback=True) == {"x": [["a]b", "c"], ["d"]]}
