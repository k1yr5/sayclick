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

@pytest.mark.parametrize(
    "text",
    [
        'x = [\n  "ok",\n  "oops\n',
        "x = [\n  'ok',\n  'still open]\n",
    ],
)
def test_fallback_rejects_unterminated_string_continuing_a_multiline_array(text: str) -> None:
    with pytest.raises(ConfigError, match=r"^<config>:1: invalid string \(unterminated string\)$"):
        parse_toml_text(text, force_fallback=True)


@pytest.mark.parametrize("char", ["\x00", "\x01", "\x1b", "\x1f", "\x7f"])
def test_fallback_rejects_raw_control_characters_in_literal_strings(char: str) -> None:
    # TOML literal strings keep backslashes verbatim, but like basic strings
    # they must not contain raw control characters other than tab. The
    # fallback parser used to accept them, while tomllib rejects them.
    with pytest.raises(ConfigError, match=r"^<config>:1: invalid string \(control character must be escaped\)$"):
        parse_toml_text("x = 'a" + char + "b'\n", force_fallback=True)

def test_fallback_allows_tab_and_printable_text_in_literal_strings() -> None:
    text = "x = 'back\\slash\tok ✓'\n"
    assert parse_toml_text(text, force_fallback=True) == {"x": "back\\slash\tok ✓"}

def test_fallback_array_items_keep_escaped_quotes_and_commas() -> None:
    text = 'x = ["a\\"b, c", \'d, e\', "f"]\n'
    assert parse_toml_text(text, force_fallback=True) == {"x": ['a"b, c', "d, e", "f"]}


def test_fallback_multiline_array_skips_blank_and_comment_lines() -> None:
    text = 'x = [\n  "a\\"b",\n\n  # note\n  "c",\n]\n'
    assert parse_toml_text(text, force_fallback=True) == {"x": ['a"b', "c"]}


def test_fallback_rejects_duplicate_keys_and_points_at_second_assignment() -> None:
    text = "a = 1\nb = 2\na = 3\n"
    with pytest.raises(ConfigError, match=r"^<config>:3: duplicate key a$"):
        parse_toml_text(text, force_fallback=True)


def test_fallback_rejects_inline_tables_with_the_offending_value() -> None:
    with pytest.raises(ConfigError, match=r"^<config>:1: unsupported TOML value '\{a = 1\}'$"):
        parse_toml_text("x = {a = 1}\n", force_fallback=True)


@pytest.mark.parametrize(
    "text",
    [
        "x = [1, 2] junk\n",
        'x = ["a]b"] trailing\n',
        "x = ['a]b'] trailing\n",
        'x = ["a\\"]b"] trailing\n',
        "x = [[1, 2], [3]] and more\n",
    ],
)
def test_fallback_reports_trailing_text_after_a_closed_array(text: str) -> None:
    # The bracket is closed; the old message called this an unterminated array.
    with pytest.raises(ConfigError, match=r"^<config>:1: unexpected text after array: "):
        parse_toml_text(text, force_fallback=True)


def test_fallback_still_reports_unterminated_arrays_and_ignores_brackets_in_strings() -> None:
    with pytest.raises(ConfigError, match=r"^<config>:1: unterminated array$"):
        parse_toml_text("x = [1, [2, 3]\n", force_fallback=True)
    # The ] inside the string does not close the array, so this is still open.
    with pytest.raises(ConfigError, match=r"^<config>:1: unterminated array$"):
        parse_toml_text('x = ["a]b"\n', force_fallback=True)
