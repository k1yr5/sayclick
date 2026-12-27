"""Dry-run guard for injected executors, and capture limit delegation."""

from __future__ import annotations

from typing import Any

import pytest

import sayclick.agent as agent_module
from conftest import ScriptedBackend
from sayclick.agent import Agent
from sayclick.backends.mock import MockBackend
from sayclick.config import Config
from sayclick.executor import ActionExecutor
from sayclick.screen import make_synthetic_frame

class LockedExecutor(ActionExecutor):
    """Live executor that refuses to be switched into dry-run mode."""

    def __init__(self) -> None:
        self._locked = False
        super().__init__(dry_run=False, kill_switch=None, settle_ms=0)
        self._locked = True
        self.execute_calls = 0

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    @dry_run.setter
    def dry_run(self, value: bool) -> None:
        if self._locked:
            raise RuntimeError("executor is locked to live mode")
        self._dry_run = bool(value)

    def execute(self, action: Any, frame_width: int, frame_height: int) -> Any:
        self.execute_calls += 1
        raise AssertionError("locked live executor must never be used in dry-run mode")

def test_locked_executor_that_raises_on_dry_run_force_is_replaced(tmp_path) -> None:
    locked = LockedExecutor()
    assert locked.dry_run is False
    agent = Agent(
        Config(trace_dir=str(tmp_path / "traces")),
        MockBackend(),
        executor=locked,
        capture_fn=lambda: make_synthetic_frame(64, 36),
    )

    # The agent must not keep an executor it could not force into dry-run.
    assert agent.executor is not locked
    assert isinstance(agent.executor, ActionExecutor)
    assert agent.executor.dry_run is True
    assert locked.dry_run is False  # the caller's object was left untouched

    result = agent.run("Open the demo folder")
    assert result.status == "completed"
    assert result.dry_run is True
    assert result.actions_executed == 3
    assert locked.execute_calls == 0

def test_capture_delegates_to_real_capture_with_configured_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frame = make_synthetic_frame(120, 80)
    calls: list[tuple[int, int]] = []

    def fake_capture(*, max_width: int, jpeg_quality: int):
        calls.append((max_width, jpeg_quality))
        return frame

    monkeypatch.setattr(agent_module, "capture_screen", fake_capture)
    config = Config(dry_run=True, max_width=800, jpeg_quality=55)
    agent = Agent(config, ScriptedBackend([], name="scripted"))

    assert agent._capture() is frame
    assert calls == [(800, 55)]
