"""Fallback TOML parser: inline arrays that reach end of input without closing."""

from __future__ import annotations

import pytest

from sayclick.config import ConfigError, parse_toml_text

@pytest.mark.parametrize(
    "text",
    [
        # Opening bracket with nothing after it.
        "x = [\n",
        # Elements but no closing bracket at end of file.
        "x = [1, 2\n",
        # Space before end of line still does not close the array.
        "x = [1, 2   \n",
        # Quoted elements that are themselves closed, array still open.
        'x = ["a", "b"\n',
        "x = ['a', 'b'\n",
        # The array continues on another line and still never closes.
        'x = ["a",\n  "b"\n',
        # Nested array open at end of input.
        "x = [[1, 2\n",
    ],
)
def test_fallback_rejects_inline_array_that_never_closes(text: str) -> None:
    with pytest.raises(ConfigError, match=r"^<config>:1: unterminated array$"):
        parse_toml_text(text, force_fallback=True)

def test_fallback_unterminated_array_does_not_swallow_following_keys() -> None:
    # An unclosed array must fail at the line where it opened instead of
    # treating the next key as part of the list or returning a partial config.
    text = "x = [1, 2\nnext = 3\n"
    with pytest.raises(ConfigError, match=r"^<config>:1: unterminated array$"):
        parse_toml_text(text, force_fallback=True)

def test_fallback_unterminated_array_reports_line_where_array_opened() -> None:
    text = "[section]\nname = 'ok'\nvalues = [\n  'a',\n  'b',\n"
    with pytest.raises(ConfigError, match=r"^<config>:3: unterminated array$"):
        parse_toml_text(text, force_fallback=True)

def test_unterminated_array_is_rejected_without_force_fallback_too() -> None:
    # The default tomllib path must also fail cleanly rather than accept a
    # truncated inline array.
    with pytest.raises(ConfigError, match=r"^Invalid TOML in <config>: "):
        parse_toml_text("x = [1, 2\n")
