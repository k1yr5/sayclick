"""Fallback TOML parser: unterminated strings inside inline arrays."""

from __future__ import annotations

import pytest

from sayclick.config import ConfigError, parse_toml_text


@pytest.mark.parametrize(
    "text",
    [
        'x = ["abc]\n',
        "x = ['abc]\n",
        'x = ["a", "b]\n',
        'x = [\n  "abc]\n',
        "x = [\n  'abc]\n",
    ],
)
def test_fallback_rejects_unterminated_string_inside_inline_array(text: str) -> None:
    # The bracket closes on the line, but a quote opened inside the array never does.
    with pytest.raises(ConfigError, match=r"^<config>:1: invalid string \(unterminated string\)$"):
        parse_toml_text(text, force_fallback=True)


def test_fallback_keeps_brackets_inside_closed_strings_in_inline_array() -> None:
    parsed = parse_toml_text("x = [\"a]b\", 'c]d']\n", force_fallback=True)

    assert parsed == {"x": ["a]b", "c]d"]}
