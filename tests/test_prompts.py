"""Tests for prompt builders and schema hint lookup."""

from __future__ import annotations

from types import SimpleNamespace

from sayclick.prompts import (
    FASTPATH_SCHEMA_HINT,
    PLANNER_SCHEMA_HINT,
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
