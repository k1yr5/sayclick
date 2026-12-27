"""Edge cases for the deterministic mock backend."""

from __future__ import annotations

import json

from sayclick.backends.base import ChatRequest
from sayclick.backends.mock import MOCK_GOAL_FALLBACK, MockBackend
from sayclick.planner import parse_plan

def _call(backend: MockBackend, purpose: str, context: dict) -> dict:
    text = backend.complete(
        ChatRequest(system="s", user="u", model="mock-fast", purpose=purpose, context=context)
    )
    return json.loads(text)

def test_plan_strips_surrounding_whitespace_from_a_real_goal() -> None:
    plan = parse_plan(_plan_text({"goal": "  Open the notes app  "}))
    assert plan.goal == "Open the notes app"

def test_plan_falls_back_for_whitespace_only_and_non_string_goals() -> None:
    for goal in ("   ", 42, None):
        plan = parse_plan(_plan_text({"goal": goal}))
        assert plan.goal == MOCK_GOAL_FALLBACK

def _plan_text(context: dict) -> str:
    return MockBackend().complete(
        ChatRequest(system="s", user="u", model="mock-planner", purpose="plan", context=context)
    )

def test_repair_with_non_mapping_original_context_still_produces_a_plan() -> None:
    data = _call_raw("repair", {"original_purpose": "plan", "original_context": ["stale"]})
    plan = parse_plan(data)
    assert plan.goal == MOCK_GOAL_FALLBACK
    assert len(plan.steps) == 3

def _call_raw(purpose: str, context: dict) -> str:
    return MockBackend().complete(
        ChatRequest(system="s", user="u", model="mock-fast", purpose=purpose, context=context)
    )

def test_decide_treats_a_boolean_or_non_integer_step_index_as_zero() -> None:
    step = {"intent": "Click OK", "hint": {"action": "click", "x": 0.5, "y": 0.5}}
    for raw_index in (True, "2", 2.0, None):
        decided = _call(MockBackend(), "decide", {"step_index": raw_index, "step": step})
        assert decided["reason"] == "Simulated fast-path: click advances step 1 (Click OK)."

def test_decide_uses_a_generic_intent_when_intent_is_not_a_string() -> None:
    step = {"intent": 99, "hint": {"action": "wait", "seconds": 1}}
    decided = _call(MockBackend(), "decide", {"step_index": 4, "step": step})
    assert decided["action"] == "wait"
    assert decided["seconds"] == 1
    assert "step 5 (the current step)" in decided["reason"]

def test_decide_falls_back_to_center_move_when_hint_lacks_an_action_key() -> None:
    step = {"intent": "Look around", "hint": {"x": 0.9, "y": 0.9}}
    decided = _call(MockBackend(), "decide", {"step_index": 0, "step": step})
    assert decided["action"] == "move"
    assert (decided["x"], decided["y"]) == (0.5, 0.5)
    assert decided["step_complete"] is True
