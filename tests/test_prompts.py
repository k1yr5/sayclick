"""Tests for prompt builders and schema hint lookup."""

from __future__ import annotations

from types import SimpleNamespace

from sayclick.planner import Plan, PlanStep
from sayclick.prompts import (
    FASTPATH_SCHEMA_HINT,
    PLANNER_SCHEMA_HINT,
    build_fastpath_user,
    build_planner_user,
    schema_hint_for,
)


def test_build_planner_user_with_observation_includes_screen_and_step_cap() -> None:
    observation = SimpleNamespace(
        summary="1280x720 JPEG (downscaled from 1920x1080, 42.0 KB, source=pillow)"
    )
    prompt = build_planner_user("Open the demo folder", observation, 5)
    assert prompt.startswith("Goal: Open the demo folder\n")
    assert (
        "Latest screen: 1280x720 JPEG (downscaled from 1920x1080, 42.0 KB, source=pillow). "
        "The frame is attached; coordinates are normalized to this frame."
    ) in prompt
    assert "A fresh frame will be captured before every fast-path micro-action." in prompt
    assert "Return the plan JSON now (5 steps maximum)." in prompt


def test_build_planner_user_without_observation_is_text_only() -> None:
    prompt = build_planner_user("Open it", None, 1)
    assert "Latest screen: No frame attached (text-only planning)." in prompt
    assert "Return the plan JSON now (1 steps maximum)." in prompt


def test_schema_hint_for_plan_and_other_purposes() -> None:
    assert schema_hint_for("plan") == PLANNER_SCHEMA_HINT
    for purpose in ("decide", "repair", ""):
        assert schema_hint_for(purpose) == FASTPATH_SCHEMA_HINT

def test_build_fastpath_user_handles_empty_success_criteria() -> None:
    plan = Plan(goal="Open it", summary="Just open it.", success_criteria=(), steps=())
    observation = SimpleNamespace(summary="1280x720 JPEG")
    prompt = build_fastpath_user(
        goal="Open it",
        plan=plan,
        step_index=0,
        observation=observation,
        last_action="none (this is the first decision)",
        finalizing=True,
        micro_attempt=0,
    )
    assert "Success criteria:\n- (none listed; judge from the goal)\n" in prompt
    assert "All 0 planned milestones have been attempted." in prompt
    assert "Current planned step: none" in prompt
    assert "Step hint" not in prompt
    assert "Micro-action attempt" not in prompt

def test_build_fastpath_user_lists_every_criterion_and_says_when_hint_is_missing() -> None:
    plan = Plan(
        goal="Save the note",
        summary="Type and save it.",
        success_criteria=("The note is saved", "The editor is clean"),
        steps=(PlanStep(index=0, intent="Type the note", hint=None),),
    )
    observation = SimpleNamespace(summary="800x600 PNG")
    prompt = build_fastpath_user(
        goal="Save the note",
        plan=plan,
        step_index=0,
        observation=observation,
        last_action="type: ok",
        finalizing=False,
        micro_attempt=1,
    )
    assert "Success criteria:\n- The note is saved\n- The editor is clean\n" in prompt
    assert 'Current planned step (1 of 1): "Type the note"' in prompt
    assert "Step hint (suggestion only; trust the screenshot): none" in prompt
    assert "Micro-action attempt for this step: 2" in prompt
    assert "Previous action result: type: ok" in prompt
    assert "FINAL VERIFICATION" not in prompt


def test_build_fastpath_user_serializes_unicode_hint_and_uses_one_based_progress() -> None:
    hint = SimpleNamespace(spec_dict=lambda: {"action": "type", "text": "café \U0001f680"})
    plan = Plan(
        goal="Paste a greeting",
        summary="Focus the field and type.",
        success_criteria=("The greeting is in the field",),
        steps=(
            PlanStep(index=0, intent="Focus the field", hint=None),
            PlanStep(index=1, intent="Type the greeting", hint=hint),
        ),
    )
    observation = SimpleNamespace(summary="1024x768 PNG")
    prompt = build_fastpath_user(
        goal="Paste a greeting",
        plan=plan,
        step_index=1,
        observation=observation,
        last_action="click: ok",
        finalizing=False,
        micro_attempt=0,
    )
    assert 'Current planned step (2 of 2): "Type the greeting"' in prompt
    assert (
        'Step hint (suggestion only; trust the screenshot): '
        '{"action": "type", "text": "café \U0001f680"}'
    ) in prompt
    assert "Micro-action attempt for this step: 1" in prompt
    assert "FINAL VERIFICATION" not in prompt
