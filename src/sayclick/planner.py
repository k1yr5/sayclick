"""Planner model: turns a goal into a validated, bounded JSON plan."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping, Optional

from .actions import PLAN_HINT_ACTIONS, Action, parse_action
from .backends.base import Backend
from .errors import AgentError, SchemaError
from .parsing import EventSink, complete_json, extract_json_object
from .perception import Observation
from .prompts import (
    PLANNER_SCHEMA_HINT,
    build_planner_system,
    build_planner_user,
)
from .util import contains_surrogate

MAX_PLAN_SUMMARY_CHARS = 500
MAX_GOAL_CHARS = 500
MAX_CRITERIA = 10
MAX_CRITERIA_CHARS = 300


@dataclass(frozen=True)
class PlanStep:
    index: int
    intent: str
    hint: Optional[Action] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "intent": self.intent,
            "hint": self.hint.spec_dict() if self.hint is not None else None,
        }


@dataclass(frozen=True)
class Plan:
    goal: str
    summary: str
    success_criteria: tuple[str, ...]
    steps: tuple[PlanStep, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "summary": self.summary,
            "success_criteria": list(self.success_criteria),
            "steps": [
                {
                    "intent": step.intent,
                    "hint": step.hint.spec_dict() if step.hint is not None else None,
                }
                for step in self.steps
            ],
        }


def _clean_text(value: Any, label: str, max_chars: int, *, required: bool) -> str:
    if value is None:
        if required:
            raise SchemaError(f"{label} is required and must be a non-empty string")
        return ""
    if not isinstance(value, str):
        raise SchemaError(f"{label} must be a string, got {type(value).__name__}")
    if contains_surrogate(value):
        raise SchemaError(f"{label} must not contain invalid Unicode surrogate code points")
    cleaned = " ".join(value.split())
    if required and not cleaned:
        raise SchemaError(f"{label} must not be empty")
    return cleaned[:max_chars]


def parse_plan(text: str, *, max_steps: int = 8, default_goal: str = "") -> Plan:
    """Validate planner JSON text and return a :class:`Plan`.

    Raises :class:`SchemaError` for any malformed or out-of-range field so the
    caller can issue a repair prompt.
    """

    data = extract_json_object(text)

    raw_goal = data.get("goal")
    if raw_goal is None or (isinstance(raw_goal, str) and not raw_goal.strip()):
        if contains_surrogate(default_goal):
            raise SchemaError("goal must not contain invalid Unicode surrogate code points")
        goal = " ".join(default_goal.split())[:MAX_GOAL_CHARS]
        if not goal:
            raise SchemaError("goal is required and must be a non-empty string")
    else:
        goal = _clean_text(raw_goal, "goal", MAX_GOAL_CHARS, required=True)

    summary = _clean_text(data.get("summary"), "summary", MAX_PLAN_SUMMARY_CHARS, required=True)

    criteria: list[str] = []
    raw_criteria = data.get("success_criteria")
    if raw_criteria is not None:
        if not isinstance(raw_criteria, list):
            raise SchemaError("success_criteria must be a list of strings")
        if len(raw_criteria) > MAX_CRITERIA:
            raise SchemaError(f"success_criteria must contain at most {MAX_CRITERIA} items")
        for index, item in enumerate(raw_criteria):
            if not isinstance(item, str) or not item.strip():
                raise SchemaError(f"success_criteria[{index}] must be a non-empty string")
            if contains_surrogate(item):
                raise SchemaError(
                    f"success_criteria[{index}] must not contain invalid Unicode surrogate code points"
                )
            criteria.append(" ".join(item.split())[:MAX_CRITERIA_CHARS])

    raw_steps = data.get("steps")
    if not isinstance(raw_steps, list):
        raise SchemaError("steps is required and must be a list")
    if not raw_steps:
        raise SchemaError("steps must contain at least one step")
    if len(raw_steps) > max_steps:
        raise SchemaError(f"steps must contain at most {max_steps} steps; got {len(raw_steps)}")

    steps: list[PlanStep] = []
    for index, raw_step in enumerate(raw_steps):
        if not isinstance(raw_step, Mapping):
            raise SchemaError(f"steps[{index}] must be a JSON object")
        intent = _clean_text(
            raw_step.get("intent"), f"steps[{index}].intent", 300, required=True
        )
        raw_hint = raw_step.get("hint")
        hint: Optional[Action] = None
        if raw_hint is not None:
            try:
                parsed = parse_action(raw_hint, allowed_actions=PLAN_HINT_ACTIONS, require_reason=False)
            except SchemaError as exc:
                raise SchemaError(f"steps[{index}].hint is invalid: {exc}") from exc
            hint = replace(parsed, reason="", step_complete=False)
        steps.append(PlanStep(index=index, intent=intent, hint=hint))

    return Plan(
        goal=goal,
        summary=summary,
        success_criteria=tuple(criteria),
        steps=tuple(steps),
    )


class Planner:
    """Uses the planner model (with JSON repair retries) to create plans."""

    def __init__(
        self,
        backend: Backend,
        *,
        max_plan_steps: int = 8,
        max_retries: int = 2,
        on_event: Optional[EventSink] = None,
        max_tokens: int = 1200,
    ) -> None:
        if max_plan_steps < 1:
            raise AgentError("max_plan_steps must be at least 1")
        self.backend = backend
        self.max_plan_steps = max_plan_steps
        self.max_retries = max(0, int(max_retries))
        self.on_event = on_event
        self.max_tokens = max_tokens

    def create_plan(self, goal: str, observation: Optional[Observation] = None) -> Plan:
        cleaned = goal.strip() if isinstance(goal, str) else ""
        if not cleaned:
            raise AgentError("Goal must be non-empty text.")
        if contains_surrogate(cleaned):
            raise AgentError("Goal must not contain invalid Unicode surrogate code points.")
        system = build_planner_system(self.max_plan_steps)
        user = build_planner_user(cleaned, observation, self.max_plan_steps)

        def parser(raw: str) -> Plan:
            return parse_plan(raw, max_steps=self.max_plan_steps, default_goal=cleaned)

        return complete_json(
            self.backend,
            model=self.backend.planner_model,
            system=system,
            user=user,
            purpose="plan",
            parser=parser,
            schema_hint=PLANNER_SCHEMA_HINT,
            context={"goal": cleaned},
            image=observation.frame if observation is not None else None,
            max_tokens=self.max_tokens,
            max_retries=self.max_retries,
            on_event=self.on_event,
            label="planner",
        )
