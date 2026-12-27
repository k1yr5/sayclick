"""Trace step_index validation edge cases."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sayclick.errors import TraceError
from sayclick.trace import load_trace


@pytest.mark.parametrize("step_index", [-1, -7])
def test_load_trace_rejects_negative_step_index(tmp_path: Path, step_index: int) -> None:
    path = tmp_path / "trace.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps({"type": "run_start", "frame": {"width": 100, "height": 50}}),
                json.dumps(
                    {
                        "type": "action",
                        "step_index": step_index,
                        "status": "dry_run",
                        "action": {"action": "wait", "seconds": 1},
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(TraceError, match=r"step_index must be an integer or null; negative values are not valid"):
        load_trace(path)
