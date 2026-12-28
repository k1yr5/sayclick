"""Regression coverage for prose quotes that mask a later JSON object."""

from __future__ import annotations

from sayclick.parsing import extract_json_object

def test_extract_recovers_object_after_unmatched_quote_in_open_brace() -> None:
    # The prose opens a brace and then a quote, so the first scan treats the
    # following complete object as string text. The quote-unaware retry must
    # still find the real object instead of failing with "no JSON object".
    reply = 'I thought {maybe "this is broken} and then {"action":"done","reason":"ok"}'
    assert extract_json_object(reply) == {"action": "done", "reason": "ok"}

def test_extract_recovers_object_after_odd_prose_quotes() -> None:
    reply = 'prefix {oops "quote} more {"ok": true}'
    assert extract_json_object(reply) == {"ok": True}
