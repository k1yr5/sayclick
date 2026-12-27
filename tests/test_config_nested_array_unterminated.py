"""Fallback TOML parser: unterminated nested inline arrays."""

from __future__ import annotations

import pytest

from sayclick.config import ConfigError, parse_toml_text


def test_fallback_rejects_unterminated_nested_inline_array() -> None:
    # The outer value ends with ']', but the nested array never closes.
    with pytest.raises(ConfigError, match=r"^<config>:1: unterminated array$"):
        parse_toml_text("x = [[1, 2]\n", force_fallback=True)
