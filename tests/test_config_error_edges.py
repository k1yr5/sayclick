"""Error-path edge cases for the fallback TOML parser and env overrides."""

from __future__ import annotations

from pathlib import Path

import pytest

from sayclick.config import ConfigError, load_config, parse_toml_text

@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("[bad name]\n", r"^<config>:1: invalid table name 'bad name'$"),
        ("x = [1, 2]]\n", r"^<config>:1: unexpected '\]' in array$"),
        ('x = "abc\\', r"^<config>:1: invalid string \(unterminated escape\)$"),
        ('x = "abc\\\n', r"^<config>:1: invalid string \(unterminated escape\)$"),
    ],
)
def test_fallback_reports_structural_errors_with_bounded_messages(text: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        parse_toml_text(text, force_fallback=True)

def test_fallback_accepts_well_formed_digits_in_surrounding_table_names() -> None:
    # Guard against over-eager table-name rejection: digits, dashes and
    # underscores are fine, only whitespace/punctuation is not.
    data = parse_toml_text("[table_1]\nx = 1\n[table-2]\ny = 2\n", force_fallback=True)
    assert data == {"table_1": {"x": 1}, "table-2": {"y": 2}}

def test_env_override_rejects_non_string_value(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"^Environment variable SAYCLICK_FPS must be a string$"):
        load_config(env={"SAYCLICK_FPS": 30}, cwd=tmp_path)  # type: ignore[dict-item]

def test_config_url_without_host_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "sayclick.toml").write_text('[model]\nbase_url = "http://:8080"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match=r"^base_url must include a host$"):
        load_config(env={}, cwd=tmp_path)
