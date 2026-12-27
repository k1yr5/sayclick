"""Trace replay must enforce the same frame-dimension upper bound as live actions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sayclick.actions import MAX_FRAME_DIMENSION
from sayclick.errors import TraceError
from sayclick.trace import load_trace


def _write_events(path: Path, events: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8")
    return path


def test_load_trace_accepts_frame_dimension_at_upper_bound(tmp_path: Path) -> None:
    path = _write_events(
        tmp_path / "max.jsonl",
        [
            {
                "type": "run_start",
                "frame": {"width": MAX_FRAME_DIMENSION, "height": MAX_FRAME_DIMENSION},
            },
            {
                "type": "action",
                "status": "executed",
                "frame": {"width": MAX_FRAME_DIMENSION, "height": MAX_FRAME_DIMENSION},
                "action": {"action": "move", "x": 1.0, "y": 1.0},
            },
        ],
    )
    trace = load_trace(path)
    assert trace.run_start["frame"] == {
        "width": MAX_FRAME_DIMENSION,
        "height": MAX_FRAME_DIMENSION,
    }
    assert len(trace.actions) == 1
    assert trace.actions[0].pixels == (MAX_FRAME_DIMENSION - 1, MAX_FRAME_DIMENSION - 1)


@pytest.mark.parametrize(
    ("events", "match"),
    [
        (
            [
                {
                    "type": "run_start",
                    "frame": {"width": MAX_FRAME_DIMENSION + 1, "height": 10},
                }
            ],
            "frame.width is too large",
        ),
        (
            [
                {
                    "type": "run_start",
                    "frame": {"width": 10, "height": MAX_FRAME_DIMENSION + 1},
                }
            ],
            "frame.height is too large",
        ),
        (
            [
                {
                    "type": "run_start",
                    "frame": {"width": 10, "height": 10},
                },
                {
                    "type": "action",
                    "status": "executed",
                    "frame": {"width": 10, "height": MAX_FRAME_DIMENSION + 1},
                    "action": {"action": "wait", "seconds": 1},
                },
            ],
            r":2: frame\.height is too large",
        ),
    ],
)
def test_load_trace_rejects_frame_dimension_above_upper_bound(
    tmp_path: Path, events: list[dict], match: str
) -> None:
    path = _write_events(tmp_path / "too-large.jsonl", events)
    with pytest.raises(TraceError, match=match) as exc_info:
        load_trace(path)
    assert str(MAX_FRAME_DIMENSION) in str(exc_info.value)
