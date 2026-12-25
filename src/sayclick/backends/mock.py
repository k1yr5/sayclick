"""Deterministic mock backend: a 3-step simulated task, no network or key."""

from __future__ import annotations

import copy
import json
from typing import Any

from .base import Backend, ChatRequest

MOCK_GOAL_FALLBACK = "Complete the simulated three-step demo task"

MOCK_STEPS: tuple[dict[str, Any], ...] = (
    {
        "intent": "Hover the demo folder icon",
        "hint": {"action": "move", "x": 0.42, "y": 0.36},
    },
    {
        "intent": "Click the demo folder icon",
        "hint": {"action": "click", "x": 0.42, "y": 0.36},
    },
    {
        "intent": "Scroll the file list to verify the result",
        "hint": {"action": "scroll", "x": 0.55, "y": 0.62, "direction": "down", "amount": 3},
    },
)


class MockBackend(Backend):
    """A fake model that always produces valid plan/decision JSON.

    The agent forces dry-run for this backend, so nothing it says is ever
    sent to the operating system.
    """

    name = "mock"

    def __init__(self, planner_model: str = "mock-planner", fast_model: str = "mock-fast") -> None:
        self.planner_model = planner_model
        self.fast_model = fast_model

    def complete(self, request: ChatRequest) -> str:
        purpose = request.purpose
        context = dict(request.context or {})
        if purpose == "repair":
            purpose = str(context.get("original_purpose") or "generic")
            original = context.get("original_context")
            context = dict(original) if isinstance(original, dict) else {}

        if purpose == "plan":
            return json.dumps(self._plan(context))
        if purpose == "decide":
            return json.dumps(self._decide(context))
        return json.dumps({"note": "mock backend: no structured task requested"})

    @staticmethod
    def _plan(context: dict[str, Any]) -> dict[str, Any]:
        goal = context.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            goal = MOCK_GOAL_FALLBACK
        return {
            "goal": goal.strip(),
            "summary": "Simulated 3-step desktop task (mock backend, dry-run only).",
            "success_criteria": [
                "Three simulated actions are recorded with validated coordinates.",
                "No real screen, mouse, or keyboard input is touched.",
            ],
            "steps": [
                {"intent": step["intent"], "hint": copy.deepcopy(step["hint"])}
                for step in MOCK_STEPS
            ],
        }

    @staticmethod
    def _decide(context: dict[str, Any]) -> dict[str, Any]:
        if context.get("finalizing") or not isinstance(context.get("step"), dict):
            return {
                "action": "done",
                "reason": "All planned steps are complete; simulated goal satisfied.",
                "step_complete": False,
            }
        step = context["step"]
        hint = step.get("hint")
        if not isinstance(hint, dict) or "action" not in hint:
            hint = {"action": "move", "x": 0.5, "y": 0.5}
        raw_index = context.get("step_index", 0)
        index = raw_index if isinstance(raw_index, int) and not isinstance(raw_index, bool) else 0
        intent = step.get("intent") if isinstance(step.get("intent"), str) else "the current step"
        action_name = hint.get("action", "move")
        return {
            **hint,
            "reason": f"Simulated fast-path: {action_name} advances step {index + 1} ({intent}).",
            "step_complete": True,
        }
