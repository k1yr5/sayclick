"""Tests for safe display of type-action previews in transcript lines."""

from __future__ import annotations

import json

from sayclick.cli import _action_brief, format_event_lines


def test_type_preview_does_not_split_json_escape_sequences() -> None:
    text = "\U0001f600" * 8  # each emoji becomes a 12-character surrogate-pair escape
    line = _action_brief({"action": "type", "text": text})
    preview = line[len("type ") :]
    assert preview.endswith('..."')
    body = preview[:-4] + '"'
    decoded = json.loads(body)
    assert text.startswith(decoded)


def test_type_preview_handles_non_ascii_near_cut_without_dangling_escape() -> None:
    text = "caf\u00e9" * 10
    line = _action_brief({"action": "type", "text": text})
    preview = line[len("type ") :]
    body = preview[:-4] + '"'
    decoded = json.loads(body)
    assert text.startswith(decoded)


def test_transcript_decision_line_uses_safe_type_preview() -> None:
    text = "\U0001f600" * 8
    lines = format_event_lines(
        {
            "type": "decision",
            "phase": "final_check",
            "action": {"action": "type", "text": text, "reason": "enter emoji"},
        }
    )
    assert len(lines) == 1
    assert "\\u..." not in lines[0]
    assert lines[0].endswith('..." - enter emoji')
