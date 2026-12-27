"""Tests for fast-path decision parsing and FastPath index validation."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sayclick.errors import SchemaError
from sayclick.fastpath import FastPath, parse_decision
from sayclick.planner import Plan, PlanStep


class _NoCallBackend:
    fast_model = "fake-vision-model"

    def complete(self, *args: object, **kwargs: object) -> object:
        raise AssertionError("backend must not be called when the decision is rejected locally")


def test_parse_decision_accepts_valid_wait_and_click_decisions() -> None:
    wait = parse_decision('{"action":"wait","seconds":2,"reason":"let the page load","step_complete":false}')
    assert wait.kind == "wait"
    assert wait.seconds == 2
    assert wait.reason == "let the page load"
    assert wait.step_complete is False

    click = parse_decision('{"action":"click","x":0.25,"y":0.75,"button":"right","clicks":2,"reason":"open menu"}')
    assert click.kind == "click"
    assert click.x == 0.25 and click.y == 0.75
    assert click.reason == "open menu"
    assert click.step_complete is False


def test_parse_decision_requires_a_reason() -> None:
    with pytest.raises(SchemaError, match="'reason' is required"):
        parse_decision('{"action":"click","x":0.5,"y":0.5}')
    with pytest.raises(SchemaError, match="'reason' must not be empty"):
        parse_decision('{"action":"wait","seconds":1,"reason":"   "}')


def test_parse_decision_rejects_actions_outside_the_fastpath_set() -> None:
    with pytest.raises(SchemaError):
        parse_decision('{"action":"drag","reason":"try to drag"}')


@pytest.mark.parametrize("step_index", [1, 2, -1])
def test_decide_rejects_out_of_range_step_index_before_calling_backend(step_index: int) -> None:
    plan = Plan(
        goal="Open the menu",
        summary="Open it.",
        success_criteria=(),
        steps=(PlanStep(index=0, intent="Open the menu"),),
    )
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    runner = FastPath(_NoCallBackend())  # type: ignore[arg-type]

    with pytest.raises(SchemaError, match=f"step_index {step_index} is out of range"):
        runner.decide(goal="Open the menu", plan=plan, step_index=step_index, observation=observation)
