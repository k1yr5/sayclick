"""Fallback TOML parser edge cases with explicit, bounded error messages."""

from __future__ import annotations

import pytest

from sayclick.config import ConfigError, parse_toml_text


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("x = 'a'b'\n", "invalid literal string"),
        ("x = [1, 2\n", "unterminated array"),
        ("x = " + "9" * 5000 + "\n", "invalid or too-large integer literal"),
        ("x = 1e999\n", "float must be finite"),
        ("x = " + "[" * 34 + "]" * 34 + "\n", "array values are nested too deeply"),
    ],
)
def test_fallback_rejects_malformed_scalars_and_arrays(text: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        parse_toml_text(text, force_fallback=True)


def test_fallback_error_includes_source_and_line_number() -> None:
    with pytest.raises(ConfigError, match=r"^sample\.toml:1: float must be finite$"):
        parse_toml_text("x = 1e999\n", source="sample.toml", force_fallback=True)
