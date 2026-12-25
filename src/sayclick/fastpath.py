"""Fast-path decision model: picks one next micro-action per tick."""

from __future__ import annotations

from typing import Any, Optional

from .actions import FASTPATH_ACTIONS, Action, parse_action
from .backends.base import Backend
from .errors import SchemaError
from .parsing import EventSink, complete_json, extract_json_object
from .perception import Observation
from .planner import Plan
from .prompts import (
    FASTPATH_SCHEMA_HINT,
    build_fastpath_system,
    build_fastpath_user,
)


def parse_decision(text: str) -> Action:
    """Validate a fast-path JSON decision. ``reason`` is mandatory."""

    data = extract_json_object(text)
    return parse_action(data, allowed_actions=FASTPATH_ACTIONS, require_reason=True)


class FastPath:
    """Cheap, vision-capable decision step with JSON repair retries."""

    def __init__(
        self,
        backend: Backend,
        *,
        max_retries: int = 2,
        on_event: Optional[EventSink] = None,
        max_tokens: int = 700,
    ) -> None:
        self.backend = backend
        self.max_retries = max(0, int(max_retries))
        self.on_event = on_event
        self.max_tokens = max_tokens

    def decide(
        self,
        *,
        goal: str,
        plan: Plan,
        step_index: int,
        observation: Observation,
        last_action: str = "none (this is the first decision)",
        finalizing: bool = False,
        micro_attempt: int = 0,
    ) -> Action:
        total_steps = len(plan.steps)
        step_context: Optional[dict[str, Any]] = None
        if not finalizing:
            if not 0 <= step_index < total_steps:
                raise SchemaError(
                    f"step_index {step_index} is out of range for a plan with {total_steps} steps"
                )
            step = plan.steps[step_index]
            step_context = {
                "intent": step.intent,
                "hint": step.hint.spec_dict() if step.hint is not None else None,
            }

        user = build_fastpath_user(
            goal=goal,
            plan=plan,
            step_index=step_index,
            observation=observation,
            last_action=last_action,
            finalizing=finalizing,
            micro_attempt=micro_attempt,
        )
        context: dict[str, Any] = {
            "goal": goal,
            "plan_summary": plan.summary,
            "success_criteria": list(plan.success_criteria),
            "total_steps": total_steps,
            "step_index": step_index,
            "step": step_context,
            "finalizing": finalizing,
            "micro_attempt": micro_attempt,
        }
        return complete_json(
            self.backend,
            model=self.backend.fast_model,
            system=build_fastpath_system(),
            user=user,
            purpose="decide",
            parser=parse_decision,
            schema_hint=FASTPATH_SCHEMA_HINT,
            context=context,
            image=observation.frame,
            max_tokens=self.max_tokens,
            max_retries=self.max_retries,
            on_event=self.on_event,
            label="fast-path",
        )
