"""Edge-case tests for planner response validation in sayclick.planner."""

from __future__ import annotations

import json

import pytest

from sayclick.errors import AgentError, SchemaError
from sayclick.planner import (
    MAX_GOAL_CHARS,
    Planner,
    Plan,
    PlanStep,
    parse_plan,
)


def _plan_payload(**overrides: object) -> str:
    payload: dict[str, object] = {
        "goal": "Open the notes",
        "summary": "Open the editor and check the notes.",
        "success_criteria": ["Notes are visible"],
        "steps": [{"intent": "Open the editor", "hint": {"action": "move", "x": 0.5, "y": 0.5}}],
    }
    payload.update(overrides)
    return json.dumps(payload)


def test_parse_plan_uses_default_goal_when_goal_is_missing_or_blank() -> None:
    missing = json.loads(_plan_payload())
    del missing["goal"]
    plan = parse_plan(json.dumps(missing), default_goal="  Open   notes  ")
    assert plan.goal == "Open notes"

    blank = parse_plan(_plan_payload(goal="   "), default_goal="Open notes")
    assert blank.goal == "Open notes"


def test_parse_plan_requires_a_goal_when_no_usable_default_is_given() -> None:
    missing = json.loads(_plan_payload())
    del missing["goal"]
    with pytest.raises(SchemaError, match="goal is required"):
        parse_plan(json.dumps(missing))
    with pytest.raises(SchemaError, match="goal is required"):
        parse_plan(json.dumps(missing), default_goal="   ")
    with pytest.raises(SchemaError, match="surrogate"):
        parse_plan(json.dumps(missing), default_goal="bad \ud800 goal")


def test_parse_plan_normalizes_whitespace_and_truncates_oversized_fields() -> None:
    long_goal = "g" * (MAX_GOAL_CHARS + 50)
    plan = parse_plan(
        _plan_payload(
            goal=long_goal,
            summary="  one   two  ",
            success_criteria=["  first\tcheck  "],
            steps=[{"intent": "  Click    save  ", "hint": None}],
        )
    )
    assert len(plan.goal) == MAX_GOAL_CHARS
    assert plan.summary == "one two"
    assert plan.success_criteria == ("first check",)
    assert plan.steps[0].intent == "Click save"
    assert plan.steps[0].hint is None


@pytest.mark.parametrize(
    ("criteria", "match"),
    [
        ("notes visible", "success_criteria must be a list"),
        (["ok"] * 11, "at most 10 items"),
        (["ok", "   "], r"success_criteria\[1\] must be a non-empty string"),
        (["ok", 7], r"success_criteria\[1\] must be a non-empty string"),
        (["ok", "bad \ud800"], r"success_criteria\[1\].*surrogate"),
    ],
)
def test_parse_plan_rejects_malformed_success_criteria(criteria: object, match: str) -> None:
    with pytest.raises(SchemaError, match=match):
        parse_plan(_plan_payload(success_criteria=criteria))


@pytest.mark.parametrize(
    ("steps", "match"),
    [
        (None, "steps is required and must be a list"),
        ([], "steps must contain at least one step"),
        ([{"intent": "a"}] * 4, "at most 3 steps; got 4"),
        (["not an object"], r"steps\[0\] must be a JSON object"),
        ([{"intent": "   "}], r"steps\[0\]\.intent must not be empty"),
        ([{"intent": "x", "hint": None}, {"intent": 5}], r"steps\[1\]\.intent must be a string"),
    ],
)
def test_parse_plan_rejects_malformed_steps(steps: object, match: str) -> None:
    with pytest.raises(SchemaError, match=match):
        parse_plan(_plan_payload(steps=steps), max_steps=3)


def test_parse_plan_wraps_invalid_hint_with_step_context() -> None:
    with pytest.raises(SchemaError, match=r"steps\[0\]\.hint is invalid"):
        parse_plan(_plan_payload(steps=[{"intent": "Click", "hint": {"action": "move", "x": 2.0, "y": 0.5}}]))


def test_parse_plan_strips_reasoning_fields_from_plan_hints() -> None:
    plan = parse_plan(
        _plan_payload(
            steps=[
                {
                    "intent": "Wait for load",
                    "hint": {"action": "wait", "seconds": 1, "reason": "loading", "step_complete": True},
                }
            ]
        )
    )
    hint = plan.steps[0].hint
    assert hint is not None
    assert hint.kind == "wait"
    assert hint.reason == ""
    assert hint.step_complete is False
    assert hint.spec_dict()["action"] == "wait"


def test_plan_and_plan_step_to_dict_shapes() -> None:
    step = PlanStep(index=0, intent="Click", hint=None)
    assert step.to_dict() == {"index": 0, "intent": "Click", "hint": None}

    plan = parse_plan(_plan_payload())
    data = plan.to_dict()
    assert data["goal"] == "Open the notes"
    assert data["success_criteria"] == ["Notes are visible"]
    assert data["steps"][0]["intent"] == "Open the editor"
    assert data["steps"][0]["hint"]["action"] == "move"


def test_planner_rejects_non_positive_max_plan_steps() -> None:
    with pytest.raises(AgentError, match="max_plan_steps must be at least 1"):
        Planner(backend=None, max_plan_steps=0)  # type: ignore[arg-type]
