"""Tests for fast-path decision parsing and FastPath index validation."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sayclick.actions import Action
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


def test_decide_rejects_any_step_index_on_an_empty_plan() -> None:
    plan = Plan(goal="Already done", summary="Nothing to do.", success_criteria=(), steps=())
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    runner = FastPath(_NoCallBackend())  # type: ignore[arg-type]

    with pytest.raises(SchemaError, match="step_index 0 is out of range for a plan with 0 steps"):
        runner.decide(goal="Already done", plan=plan, step_index=0, observation=observation)


def test_decide_finalizing_skips_step_range_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_complete_json(backend: object, **kwargs: object) -> object:
        captured.update(kwargs)
        parser = kwargs["parser"]
        assert callable(parser)
        return parser('{"action":"done","reason":"goal satisfied","step_complete":false}')

    monkeypatch.setattr("sayclick.fastpath.complete_json", fake_complete_json)
    plan = Plan(
        goal="Open the menu",
        summary="Open it.",
        success_criteria=(),
        steps=(PlanStep(index=0, intent="Open the menu"),),
    )
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    runner = FastPath(_NoCallBackend())  # type: ignore[arg-type]

    # During final verification there is no current step, so an out-of-range
    # step_index must be ignored rather than rejected before the backend runs.
    action = runner.decide(
        goal="Open the menu",
        plan=plan,
        step_index=99,
        observation=observation,
        finalizing=True,
    )

    assert action.kind == "done"
    context = captured["context"]
    assert isinstance(context, dict)
    assert context["finalizing"] is True
    assert context["step"] is None
    assert "FINAL VERIFICATION" in str(captured["user"])


def test_fastpath_clamps_negative_max_retries_and_sends_the_observation_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_complete_json(backend: object, **kwargs: object) -> object:
        captured.update(kwargs)
        parser = kwargs["parser"]
        assert callable(parser)
        return parser('{"action":"wait","seconds":1,"reason":"still loading","step_complete":false}')

    monkeypatch.setattr("sayclick.fastpath.complete_json", fake_complete_json)
    plan = Plan(
        goal="Open the menu",
        summary="Open it.",
        success_criteria=(),
        steps=(PlanStep(index=0, intent="Open the menu"),),
    )
    observation = SimpleNamespace(frame="BASE64FRAME", summary="800x600 PNG")
    runner = FastPath(_NoCallBackend(), max_retries=-3)  # type: ignore[arg-type]

    assert runner.max_retries == 0
    action = runner.decide(goal="Open the menu", plan=plan, step_index=0, observation=observation)

    assert action.kind == "wait"
    assert captured["max_retries"] == 0
    assert captured["model"] == "fake-vision-model"
    assert captured["image"] == "BASE64FRAME"
    assert captured["purpose"] == "decide"
    context = captured["context"]
    assert isinstance(context, dict)
    assert context["total_steps"] == 1
    assert context["step_index"] == 0
    assert context["step"] == {"intent": "Open the menu", "hint": None}

class _RecordingBackend:
    fast_model = "fake-vision-model"

    def __init__(self) -> None:
        self.requests: list[object] = []

    def complete(self, request: object) -> str:
        self.requests.append(request)
        return '{"action":"done","reason":"goal already satisfied","step_complete":true}'

def test_decide_finalizing_skips_step_bounds_and_forwards_finalizing_context() -> None:
    plan = Plan(
        goal="Open the menu",
        summary="Open it.",
        success_criteria=(),
        steps=(PlanStep(index=0, intent="Open the menu"),),
    )
    frame = object()
    observation = SimpleNamespace(frame=frame, summary="800x600 PNG")
    backend = _RecordingBackend()
    runner = FastPath(backend)  # type: ignore[arg-type]

    action = runner.decide(
        goal="Open the menu",
        plan=plan,
        step_index=7,
        observation=observation,
        finalizing=True,
        micro_attempt=3,
    )

    assert action.kind == "done"
    assert len(backend.requests) == 1
    request = backend.requests[0]
    assert request.image is frame
    assert request.context["finalizing"] is True
    assert request.context["step"] is None
    assert request.context["micro_attempt"] == 3
    assert request.context["step_index"] == 7

def test_fastpath_clamps_negative_max_retries_to_zero() -> None:
    assert FastPath(_NoCallBackend(), max_retries=-4).max_retries == 0  # type: ignore[arg-type]


def test_fastpath_forwards_custom_max_tokens_in_the_backend_request() -> None:
    plan = Plan(
        goal="Open the menu",
        summary="Open it.",
        success_criteria=(),
        steps=(PlanStep(index=0, intent="Open the menu"),),
    )
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    backend = _RecordingBackend()
    runner = FastPath(backend, max_tokens=321)  # type: ignore[arg-type]

    action = runner.decide(goal="Open the menu", plan=plan, step_index=0, observation=observation)

    assert action.kind == "done"
    assert len(backend.requests) == 1
    assert backend.requests[0].max_tokens == 321


def test_decide_forwards_step_hint_spec_without_reasoning_metadata() -> None:
    hint = Action(kind="click", x=0.5, y=0.25, reason="the menu button", step_complete=True)
    plan = Plan(
        goal="Open the menu",
        summary="Open it.",
        success_criteria=("Menu is open",),
        steps=(PlanStep(index=0, intent="Open the menu", hint=hint),),
    )
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    backend = _RecordingBackend()
    runner = FastPath(backend)  # type: ignore[arg-type]

    runner.decide(goal="Open the menu", plan=plan, step_index=0, observation=observation)

    context = backend.requests[0].context
    # The hint reaches the model as parameters only: reason/step_complete belong
    # to the planner and must not leak into the fast-path step context.
    assert context["step"] == {
        "intent": "Open the menu",
        "hint": {"action": "click", "x": 0.5, "y": 0.25, "button": "left", "clicks": 1},
    }
    assert context["success_criteria"] == ["Menu is open"]
    assert context["total_steps"] == 1
    assert context["step_index"] == 0
    assert context["finalizing"] is False


def test_decide_selects_the_requested_later_step_from_a_multi_step_plan() -> None:
    click_hint = Action(kind="click", x=0.5, y=0.25, reason="the menu button", step_complete=True)
    wait_hint = Action(kind="wait", seconds=2, reason="let the menu animate")
    plan = Plan(
        goal="Open settings",
        summary="Open the menu and wait for it.",
        success_criteria=("Settings is visible",),
        steps=(
            PlanStep(index=0, intent="Open the menu", hint=click_hint),
            PlanStep(index=1, intent="Wait for the menu to finish opening", hint=wait_hint),
        ),
    )
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    backend = _RecordingBackend()
    runner = FastPath(backend)  # type: ignore[arg-type]

    runner.decide(
        goal="Open settings",
        plan=plan,
        step_index=1,
        observation=observation,
        micro_attempt=2,
    )

    assert len(backend.requests) == 1
    context = backend.requests[0].context
    assert context["total_steps"] == 2
    assert context["step_index"] == 1
    assert context["micro_attempt"] == 2
    assert context["step"] == {
        "intent": "Wait for the menu to finish opening",
        "hint": {"action": "wait", "seconds": 2},
    }
    # The earlier step's intent and click hint must not leak into step 1.
    assert "Open the menu" not in str(context["step"])
    assert "the menu button" not in str(context["step"])
    # The plan itself stays untouched across decisions.
    assert plan.steps[1].intent == "Wait for the menu to finish opening"


def test_decide_forwards_on_event_sink_to_complete_json(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_complete_json(backend: object, **kwargs: object) -> object:
        captured.update(kwargs)
        parser = kwargs["parser"]
        assert callable(parser)
        return parser('{"action":"wait","seconds":1,"reason":"still loading"}')

    def record_event(kind: str, payload: dict[str, object]) -> None:
        pass

    monkeypatch.setattr("sayclick.fastpath.complete_json", fake_complete_json)
    plan = Plan(
        goal="Open the menu",
        summary="Open it.",
        success_criteria=(),
        steps=(PlanStep(index=0, intent="Open the menu"),),
    )
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    runner = FastPath(_NoCallBackend(), on_event=record_event)  # type: ignore[arg-type]

    action = runner.decide(goal="Open the menu", plan=plan, step_index=0, observation=observation)

    assert action.kind == "wait"
    assert captured["on_event"] is record_event
    assert captured["label"] == "fast-path"


def test_decide_finalizing_still_skips_bounds_on_an_empty_plan() -> None:
    plan = Plan(goal="Already done", summary="Nothing to do.", success_criteria=(), steps=())
    observation = SimpleNamespace(frame=None, summary="800x600 PNG")
    backend = _RecordingBackend()
    runner = FastPath(backend)  # type: ignore[arg-type]

    action = runner.decide(
        goal="Already done",
        plan=plan,
        step_index=-1,
        observation=observation,
        finalizing=True,
    )

    assert action.kind == "done"
    assert len(backend.requests) == 1
    context = backend.requests[0].context
    assert context["finalizing"] is True
    assert context["step"] is None
    assert context["total_steps"] == 0
    assert context["step_index"] == -1
