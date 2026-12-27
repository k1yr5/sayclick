"""TOML parser selection when neither tomllib nor tomli can be imported."""

from __future__ import annotations

import sys

import pytest

from sayclick.config import parse_toml_text


def test_parse_toml_text_uses_fallback_when_both_toml_libraries_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "tomllib", None)
    monkeypatch.setitem(sys.modules, "tomli", None)
    assert parse_toml_text("x = 1\n") == {"x": 1}
