"""Edge cases for extract_json_object candidate selection."""

from __future__ import annotations

import pytest

from sayclick.errors import SchemaError
from sayclick.parsing import extract_json_object

def test_extract_returns_the_outermost_object_not_a_nested_one() -> None:
    parsed = extract_json_object('{"step": {"action": "move", "x": 0.5}, "reason": "outer"}')
    assert parsed == {"step": {"action": "move", "x": 0.5}, "reason": "outer"}

def test_extract_skips_a_balanced_but_invalid_object_and_keeps_scanning() -> None:
    text = 'Draft {not: valid json} then the real one: {"action": "done", "reason": "ok"}'
    assert extract_json_object(text) == {"action": "done", "reason": "ok"}

def test_extract_ignores_quotes_in_prose_before_the_object() -> None:
    text = 'The user typed "hello" and then the model replied {"a": "say \\"hi\\"", "b": 1}'
    assert extract_json_object(text) == {"a": 'say "hi"', "b": 1}

def test_extract_rejects_a_fenced_array_even_when_an_object_follows() -> None:
    text = '```json\n[{"action": "done"}]\n```\nMaybe this instead: {"action": "done", "reason": "ok"}'
    with pytest.raises(SchemaError, match="JSON array"):
        extract_json_object(text)


def test_extract_reports_plain_array_and_scalar_replies() -> None:
    with pytest.raises(SchemaError, match=r"expected a single JSON object, got a JSON array"):
        extract_json_object("[1, 2, 3]")
    with pytest.raises(SchemaError, match=r"no JSON object found in model output"):
        extract_json_object('"just a string"')

def test_extract_handles_escaped_backslash_right_before_the_closing_quote() -> None:
    assert extract_json_object(r'{"path": "C:\\\\dir\\\\", "ok": true}') == {
        "path": "C:\\\\dir\\\\",
        "ok": True,
    }

def test_extract_accepts_closing_fence_with_trailing_explanation() -> None:
    text = '```json\n{"action": "wait", "seconds": 1}\n```\nI chose a short wait.'
    assert extract_json_object(text) == {"action": "wait", "seconds": 1}


def test_extract_turns_pathologically_deep_json_into_a_schema_error() -> None:
    # Brace scanning is iterative; the decoder recursion limit must still surface
    # as a clean SchemaError so the repair loop can respond instead of crashing.
    text = "{" * 2000 + "}" * 2000
    with pytest.raises(SchemaError, match="could not parse JSON object"):
        extract_json_object(text)
