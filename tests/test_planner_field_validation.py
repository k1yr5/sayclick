"""Edge-case tests for planner field validation: summary, goal, limits."""

from __future__ import annotations

import json

import pytest

from sayclick.errors import AgentError, SchemaError
from sayclick.planner import (
    MAX_CRITERIA,
    MAX_CRITERIA_CHARS,
    Planner,
    parse_plan,
)

def _payload(**overrides: object) -> str:
    payload: dict[str, object] = {
        "goal": "Open the notes",
        "summary": "Open the editor and check the notes.",
        "success_criteria": ["Notes are visible"],
        "steps": [{"intent": "Open the editor"}],
    }
    payload.update(overrides)
    return json.dumps(payload)

def test_missing_or_blank_summary_is_rejected() -> None:
    missing = json.loads(_payload())
    del missing["summary"]
    with pytest.raises(SchemaError, match="summary is required"):
        parse_plan(json.dumps(missing))
    with pytest.raises(SchemaError, match="summary is required"):
        parse_plan(_payload(summary=None))
    with pytest.raises(SchemaError, match="summary must not be empty"):
        parse_plan(_payload(summary="   \t "))

def test_non_string_summary_and_goal_report_their_types() -> None:
    with pytest.raises(SchemaError, match="summary must be a string, got int"):
        parse_plan(_payload(summary=7))
    with pytest.raises(SchemaError, match="goal must be a string, got list"):
        parse_plan(_payload(goal=["Open"]))

def test_surrogate_summary_and_non_string_goal_default_are_rejected() -> None:
    with pytest.raises(SchemaError, match="summary must not contain invalid Unicode surrogate"):
        parse_plan(_payload(summary="bad \udc00 summary"))
    missing = json.loads(_payload())
    del missing["goal"]
    with pytest.raises(SchemaError, match="goal must not contain invalid Unicode surrogate"):
        parse_plan(json.dumps(missing), default_goal="  ok \ud800 ")

def test_success_criteria_items_are_whitespace_normalized_and_truncated() -> None:
    long_item = "c" * (MAX_CRITERIA_CHARS + 25)
    plan = parse_plan(_payload(success_criteria=["  first\t\tcheck ", long_item]))
    assert plan.success_criteria[0] == "first check"
    assert len(plan.success_criteria[1]) == MAX_CRITERIA_CHARS

def test_success_criteria_accepts_exactly_the_maximum_count() -> None:
    plan = parse_plan(_payload(success_criteria=[f"check {i}" for i in range(MAX_CRITERIA)]))
    assert len(plan.success_criteria) == MAX_CRITERIA

def test_step_intent_is_truncated_to_300_characters() -> None:
    plan = parse_plan(_payload(steps=[{"intent": "i" * 350}]))
    assert len(plan.steps[0].intent) == 300

def test_default_step_limit_is_eight() -> None:
    ok = parse_plan(_payload(steps=[{"intent": f"step {i}"} for i in range(8)]))
    assert len(ok.steps) == 8
    with pytest.raises(SchemaError, match="at most 8 steps; got 9"):
        parse_plan(_payload(steps=[{"intent": f"step {i}"} for i in range(9)]))

@pytest.mark.parametrize("goal", [None, 123, ["open"], {"text": "open"}])
def test_create_plan_rejects_non_string_goals_before_calling_the_backend(goal: object) -> None:
    class NoCallBackend:
        def complete(self, request):  # pragma: no cover - must not be reached
            raise AssertionError("backend should not be called")

    planner = Planner(NoCallBackend())
    with pytest.raises(AgentError, match="Goal must be non-empty text"):
        planner.create_plan(goal)  # type: ignore[arg-type]

def test_planner_clamps_negative_max_retries_to_zero() -> None:
    planner = Planner(backend=None, max_retries=-3)  # type: ignore[arg-type]
    assert planner.max_retries == 0

def test_planner_negative_max_plan_steps_is_rejected() -> None:
    with pytest.raises(AgentError, match="max_plan_steps must be at least 1"):
        Planner(backend=None, max_plan_steps=-1)  # type: ignore[arg-type]
