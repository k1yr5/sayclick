"""Fallback TOML parser: unterminated strings inside nested inline arrays."""

from __future__ import annotations

import pytest

from sayclick.config import ConfigError, parse_toml_text


def test_fallback_rejects_unterminated_string_in_nested_inline_array() -> None:
    # The outer inline array is closed, but its nested child keeps a string open.
    with pytest.raises(ConfigError, match=r"^<config>:1: unterminated string in array$"):
        parse_toml_text('x = [["a]]\n', force_fallback=True)
