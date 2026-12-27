"""Agent loop: an executor-reported kill ends the run and records a killed trace."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from conftest import FakeClock
from sayclick.actions import Action
from sayclick.agent import Agent
from sayclick.backends.mock import MockBackend
from sayclick.config import Config
from sayclick.executor import ActionExecutor, ExecutionResult
from sayclick.screen import make_synthetic_frame
from sayclick.trace import load_trace

class KilledExecutor(ActionExecutor):
    """Executor that reports the kill switch fired while the action ran."""

    def __init__(self) -> None:
        super().__init__(dry_run=True, kill_switch=None, settle_ms=0)
        self.calls = 0

    def execute(self, action: Action, frame_width: int, frame_height: int) -> ExecutionResult:
        self.calls += 1
        return ExecutionResult(
            status="killed",
            pixels=None,
            detail="kill switch pressed during wait",
            driver="test-double",
            duration_ms=4.0,
        )

def test_executor_reported_kill_ends_the_run_without_further_decisions(tmp_path: Path) -> None:
    clock = FakeClock()
    events: list[dict[str, Any]] = []
    config = Config(trace_dir=str(tmp_path / "traces"))
    executor = KilledExecutor()
    agent = Agent(
        config,
        MockBackend(),
        executor=executor,
        capture_fn=lambda: make_synthetic_frame(64, 36),
        on_event=events.append,
        clock=clock.clock,
        sleep=clock.sleep,
    )

    result = agent.run("Open the demo folder")

    assert result.status == "killed"
    assert result.actions_executed == 1
    assert result.steps_completed == 0
    assert result.message == "kill switch triggered during action execution"
    assert executor.calls == 1
    assert clock.sleeps == []

    action_events = [event for event in events if event["type"] == "action"]
    assert len(action_events) == 1
    assert action_events[0]["status"] == "killed"
    assert action_events[0]["driver"] == "test-double"
    assert action_events[0]["detail"] == "kill switch pressed during wait"

    finish = [event for event in events if event["type"] == "finish"][-1]
    assert finish["status"] == "killed"
    assert finish["actions_executed"] == 1
    assert "kill switch" in finish["message"]

    trace = load_trace(result.trace_path)
    assert trace.status == "killed"
    assert trace.finish is not None and trace.finish["status"] == "killed"
    assert len(trace.actions) == 1
    assert trace.actions[0].status == "killed"
    # The loader resolves pixels from the recorded coordinates and frame.
    assert trace.actions[0].pixels == (26, 13)
    assert trace.actions[0].detail == "kill switch pressed during wait"
