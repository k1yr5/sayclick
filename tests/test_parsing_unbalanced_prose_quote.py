"""extract_json_object: prose with a stray brace and an unbalanced quote."""

from __future__ import annotations

import pytest

from sayclick.errors import SchemaError
from sayclick.parsing import extract_json_object


def test_object_after_stray_brace_and_unbalanced_prose_quote() -> None:
    text = 'I will open { the panel and then he said "oops {"action": "click", "x": 0.5, "y": 0.5}'
    assert extract_json_object(text) == {"action": "click", "x": 0.5, "y": 0.5}


def test_escaped_quote_in_prose_still_leaks_only_on_failed_scan() -> None:
    text = 'note { he wrote \\"hi, then {"ok": true}'
    assert extract_json_object(text) == {"ok": True}


def test_braces_inside_string_values_still_parse_normally() -> None:
    text = 'use { carefully: {"text": "a } b { c", "n": 1}'
    assert extract_json_object(text) == {"text": "a } b { c", "n": 1}


def test_still_rejects_when_no_complete_object_exists() -> None:
    with pytest.raises(SchemaError):
        extract_json_object('note { and a lone " quote {"a": 1')
