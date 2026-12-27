"""Trace write failures on error/finish must never mask the original failure."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import pytest

import sayclick.agent as agent_module
from conftest import ScriptedBackend
from sayclick.agent import Agent
from sayclick.config import Config
from sayclick.errors import ModelFormatError, TraceError
from sayclick.screen import make_synthetic_frame
from sayclick.trace import TraceWriter, load_trace

class FailingFinishWriter(TraceWriter):
    """TraceWriter whose error/finish writes fail, simulating a full disk."""

    instances: list["FailingFinishWriter"] = []

    def __init__(self, path: Any, **kwargs: Any) -> None:
        super().__init__(path, **kwargs)
        self.rejected: list[str] = []
        self.closed = False
        FailingFinishWriter.instances.append(self)

    def write(self, event: str | Mapping[str, Any], **fields: Any) -> dict[str, Any]:
        kind = event if isinstance(event, str) else event.get("type")
        if kind in ("error", "finish"):
            self.rejected.append(str(kind))
            raise TraceError(f"simulated disk full while writing {kind}")
        return super().write(event, **fields)

    def close(self) -> None:
        self.closed = True
        super().close()

def test_error_and_finish_trace_failures_do_not_mask_backend_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FailingFinishWriter.instances.clear()
    monkeypatch.setattr(agent_module, "TraceWriter", FailingFinishWriter)
    backend = ScriptedBackend([ModelFormatError("model returned unusable garbage")])
    agent = Agent(
        Config(trace_dir=str(tmp_path / "traces"), max_retries=0),
        backend,
        capture_fn=lambda: make_synthetic_frame(64, 36),
    )

    with pytest.raises(ModelFormatError, match="model returned unusable garbage"):
        agent.run("Open the demo folder")

    assert len(FailingFinishWriter.instances) == 1
    writer = FailingFinishWriter.instances[0]
    assert writer.rejected == ["error", "finish"]
    assert writer.closed is True
    assert agent._trace is None

    # Events written before the failure are intact and readable.
    trace = load_trace(Path(writer.path))
    assert [event["type"] for event in trace.events] == ["run_start", "frame"]
    assert trace.status == "incomplete"
