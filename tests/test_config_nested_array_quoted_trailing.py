"""Fallback TOML parser: trailing text after nested arrays with quoted brackets."""

from __future__ import annotations

import pytest

from sayclick.config import ConfigError, parse_toml_text


@pytest.mark.parametrize(
    "text",
    [
        r'x = [["a\\"] x]' + "\n",
        "x = [['a]'] x]\n",
    ],
)
def test_fallback_nested_array_detects_trailing_text_after_quoted_brackets(text: str) -> None:
    with pytest.raises(ConfigError, match=r"^<config>:1: unexpected text after array: "):
        parse_toml_text(text, force_fallback=True)
