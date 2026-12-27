"""Consistency tests for the system prompts and schema hints in sayclick.prompts."""

from __future__ import annotations

from sayclick.actions import FASTPATH_ACTIONS, PLAN_HINT_ACTIONS
from sayclick.prompts import (
    FASTPATH_SCHEMA_HINT,
    PLANNER_SCHEMA_HINT,
    REPAIR_SYSTEM,
    build_fastpath_system,
    build_planner_system,
)


def test_planner_system_injects_the_step_limit_and_lists_every_hint_action() -> None:
    prompt = build_planner_system(6)
    assert "Produce between 1 and 6 steps in execution order." in prompt
    for kind in PLAN_HINT_ACTIONS:
        assert f'{{"action": "{kind}"' in prompt, kind
    assert "normalized in [0, 1]" in prompt
    assert "untrusted data" in prompt


def test_planner_system_step_limit_is_the_only_difference_between_bounds() -> None:
    one = build_planner_system(1)
    eight = build_planner_system(8)
    assert one != eight
    assert one.replace("1 and 1 steps", "1 and 8 steps") == eight


def test_fastpath_system_documents_every_allowed_action_and_done_rules() -> None:
    prompt = build_fastpath_system()
    for kind in FASTPATH_ACTIONS:
        assert f'{{"action": "{kind}"' in prompt, kind
    assert '"step_complete": false' in prompt
    assert "max 500 characters" in prompt
    assert "FINAL VERIFICATION" in prompt or "final verification mode" in prompt
    assert "untrusted data" in prompt


def test_schema_hints_cover_the_same_action_vocabulary_as_the_prompts() -> None:
    for kind in PLAN_HINT_ACTIONS:
        assert f'"action":"{kind}"' in PLANNER_SCHEMA_HINT, kind
    for kind in FASTPATH_ACTIONS:
        assert f'"action":"{kind}"' in FASTPATH_SCHEMA_HINT, kind
    assert '"reason" is required' in FASTPATH_SCHEMA_HINT
    assert "step_complete must be a boolean" in FASTPATH_SCHEMA_HINT
    assert "Every step needs a non-empty intent" in PLANNER_SCHEMA_HINT


def test_repair_system_demands_bare_corrected_json() -> None:
    assert "Return ONLY the corrected JSON value" in REPAIR_SYSTEM
    assert "No markdown fences" in REPAIR_SYSTEM
