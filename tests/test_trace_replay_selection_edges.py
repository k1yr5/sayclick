"""Edge cases for trace event selection and frame fallback during replay."""

from __future__ import annotations

import json
from pathlib import Path

from sayclick.trace import load_trace, replay_trace

def _write(path: Path, events: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    return path

def test_only_the_first_plan_and_finish_events_are_selected(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "dup.jsonl",
        [
            {"type": "run_start", "goal": "g", "frame": {"width": 10, "height": 10}},
            {"type": "plan", "summary": "first plan"},
            {"type": "plan", "summary": "second plan"},
            {"type": "finish", "status": "completed"},
            {"type": "finish", "status": "failed"},
        ],
    )
    trace = load_trace(path)
    assert trace.plan is not None and trace.plan["summary"] == "first plan"
    assert trace.finish is not None and trace.finish["status"] == "completed"
    assert trace.status == "completed"
    # Every event stays available in the raw event list for inspection.
    assert [event["type"] for event in trace.events] == [
        "run_start",
        "plan",
        "plan",
        "finish",
        "finish",
    ]

def test_action_with_null_frame_falls_back_to_the_run_start_frame(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "fallback.jsonl",
        [
            {"type": "run_start", "goal": "g", "frame": {"width": 11, "height": 5}},
            {
                "type": "action",
                "status": "executed",
                "frame": None,
                "action": {"action": "move", "x": 1, "y": 1},
            },
        ],
    )
    replay = replay_trace(path)
    assert replay.steps[0].pixels == (10, 4)
    assert (replay.steps[0].recorded.frame_width, replay.steps[0].recorded.frame_height) == (11, 5)

def test_null_run_start_frame_is_allowed_when_each_action_carries_a_frame(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "own-frame.jsonl",
        [
            {"type": "run_start", "goal": "g", "frame": None},
            {
                "type": "action",
                "status": "executed",
                "frame": {"width": 4, "height": 2},
                "action": {"action": "click", "x": 1, "y": 0},
            },
        ],
    )
    trace = load_trace(path)
    assert trace.run_start["frame"] is None
    assert trace.actions[0].pixels == (3, 0)
    assert trace.actions[0].frame_width == 4

def test_unknown_event_types_are_ignored_for_actions_but_kept_in_events(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "extra.jsonl",
        [
            {"type": "run_start", "goal": "g", "frame": {"width": 8, "height": 8}},
            {"type": "custom_metric", "value": 3},
            {"type": "warning", "message": "screen looked odd"},
            {"type": "finish", "status": "completed"},
        ],
    )
    trace = load_trace(path)
    assert trace.actions == ()
    assert [event["type"] for event in trace.events] == [
        "run_start",
        "custom_metric",
        "warning",
        "finish",
    ]
    replay = replay_trace(path)
    assert replay.replayed_count == 0 and replay.skipped_count == 0
    assert replay.to_dict()["goal"] == "g"
