"""Executor: driver-raised ExecutorError messages must pass through unchanged."""

from __future__ import annotations

import pytest
from conftest import FakeClock, FakeKillSwitch

from sayclick.actions import parse_action
from sayclick.errors import ExecutorError
from sayclick.executor import ActionExecutor


class _RefusingDriver:
    name = "refusing"

    def move(self, x: int, y: int) -> None:
        raise ExecutorError("driver refused move")


def test_driver_executor_error_is_not_wrapped_again() -> None:
    executor = ActionExecutor(
        dry_run=False,
        driver=_RefusingDriver(),
        kill_switch=FakeKillSwitch(),
        settle_ms=0,
        clock=FakeClock().clock,
        sleeper=lambda seconds: None,
    )
    with pytest.raises(ExecutorError) as excinfo:
        executor.execute(parse_action({"action": "move", "x": 0.5, "y": 0.5}), 100, 100)
    assert str(excinfo.value) == "driver refused move"
    assert excinfo.value.__cause__ is None
