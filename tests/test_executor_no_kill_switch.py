"""Executor: live runs without a kill switch still execute actions."""

from __future__ import annotations

from conftest import FakeClock, FakeDriver

from sayclick.actions import parse_action
from sayclick.executor import ActionExecutor


def test_execute_without_kill_switch_runs_normally() -> None:
    driver = FakeDriver()
    executor = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=None,
        settle_ms=0,
        clock=FakeClock().clock,
        sleeper=lambda seconds: None,
    )
    result = executor.execute(parse_action({"action": "move", "x": 0.5, "y": 0.5}), 100, 100)
    assert result.status == "executed"
    assert driver.calls == [("move", 50, 50)]
    assert executor._kill_poll() is False
