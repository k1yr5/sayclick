"""End-to-end agent loop tests: mock mode, dry-run fallback, repair, budgets, kill switch."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import sayclick.agent as agent_module
from conftest import FakeClock, FakeDriver, FakeKillSwitch, ScriptedBackend
from sayclick.agent import Agent
from sayclick.backends.mock import MockBackend
from sayclick.config import Config
from sayclick.errors import AgentError, ModelFormatError, ScreenUnavailableError
from sayclick.executor import ActionExecutor
from sayclick.screen import make_synthetic_frame
from sayclick.trace import load_trace


def plan_json(steps: list[dict], *, goal: str = "Test goal", summary: str = "Test plan") -> str:
    return json.dumps(
        {
            "goal": goal,
            "summary": summary,
            "success_criteria": ["Goal verified on screen"],
            "steps": steps,
        }
    )


def decision_json(action: dict) -> str:
    return json.dumps(action)


def synthetic(width: int = 100, height: int = 100):
    return lambda: make_synthetic_frame(width, height)


# ---------------------------------------------------------------------------
# Mock backend end-to-end
# ---------------------------------------------------------------------------


def test_mock_agent_end_to_end_without_key_or_display(tmp_path: Path, monkeypatch) -> None:
    # Prove the mock path never calls the real screen capture.
    monkeypatch.setattr(
        agent_module, "capture_screen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("real capture"))
    )
    events: list[dict] = []
    config = Config(trace_dir=str(tmp_path / "traces"))
    agent = Agent(config, MockBackend(), on_event=events.append)
    result = agent.run("Open the demo folder and verify the three files")

    assert result.status == "completed"
    assert result.completed is True
    assert result.dry_run is True
    assert result.backend == "mock"
    assert result.actions_executed == 3
    assert result.steps_completed == 3
    assert result.max_steps == 12
    assert result.message == ""
    assert result.plan is not None and len(result.plan.steps) == 3
    assert result.trace_path.is_file()
    assert result.trace_path.parent == tmp_path / "traces"

    payload = result.to_dict()
    assert payload["status"] == "completed"
    assert payload["plan"]["steps"][0]["intent"] == "Hover the demo folder icon"
    json.dumps(payload)

    trace = load_trace(result.trace_path)
    assert trace.run_start["dry_run"] is True
    assert trace.run_start["mode"] == "mock"
    assert trace.run_start["backend"] == "mock"
    assert trace.run_start["max_steps"] == 12
    assert trace.run_start["goal"] == "Open the demo folder and verify the three files"
    assert trace.status == "completed"
    assert len(trace.actions) == 3
    assert [a.action.kind for a in trace.actions] == ["move", "click", "scroll"]
    assert [a.pixels for a in trace.actions] == [(403, 194), (403, 194), (527, 334)]
    assert all(a.status == "dry_run" for a in trace.actions)
    assert trace.finish is not None
    assert trace.finish["actions_executed"] == 3
    assert trace.finish["steps_completed"] == 3
    assert trace.finish["trace"] == str(result.trace_path)

    decisions = [event for event in trace.events if event["type"] == "decision"]
    assert len(decisions) == 4
    assert [d["action"]["action"] for d in decisions] == ["move", "click", "scroll", "done"]
    assert [d["phase"] for d in decisions] == ["step", "step", "step", "final_check"]
    assert decisions[-1]["step_index"] is None
    assert decisions[-1]["action"]["reason"].startswith("All planned steps are complete")

    action_events = [event for event in trace.events if event["type"] == "action"]
    assert len(action_events) == 3
    assert action_events[0]["pixels"] == [403, 194]
    assert action_events[0]["frame"] == {"width": 960, "height": 540, "source": "synthetic"}
    assert action_events[0]["detail"] == "would move pointer to (0.42, 0.36) -> pixel (403, 194)"
    assert action_events[0]["driver"] == "dry-run"

    assert events == list(trace.events)
    assert [event["type"] for event in events] == [
        "run_start",
        "frame",
        "plan",
        "decision",
        "action",
        "decision",
        "action",
        "decision",
        "action",
        "decision",
        "finish",
    ]


def test_mock_is_always_dry_run_even_when_live_requested(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        agent_module, "capture_screen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("real capture"))
    )
    config = Config(dry_run=False, trace_dir=str(tmp_path / "traces"))
    agent = Agent(config, MockBackend())
    result = agent.run("Open the demo folder")
    assert result.dry_run is True
    assert result.completed is True
    trace = load_trace(result.trace_path)
    assert trace.run_start["dry_run"] is True
    assert trace.run_start["mode"] == "mock"
    assert all(a.status == "dry_run" and a.detail.startswith("would ") for a in trace.actions)
    assert agent.executor.dry_run is True
    assert agent._kill_switch is None


def test_mock_budget_exhausted_before_completion(tmp_path: Path) -> None:
    config = Config(max_steps=2, trace_dir=str(tmp_path / "traces"))
    result = Agent(config, MockBackend()).run("Open the demo folder")
    assert result.status == "budget_exhausted"
    assert result.completed is False
    assert result.actions_executed == 2
    assert result.steps_completed == 2
    assert "max-step budget of 2 action(s) reached before completion" in result.message
    trace = load_trace(result.trace_path)
    assert trace.status == "budget_exhausted"
    assert trace.finish is not None and trace.finish["status"] == "budget_exhausted"
    assert "max-step budget" in trace.finish["message"]
    assert len(trace.actions) == 2
    decisions = [e for e in trace.events if e["type"] == "decision"]
    assert len(decisions) == 3  # third decision was proposed but never executed
    assert decisions[-1]["action"]["action"] == "scroll"


def test_mock_budget_of_exactly_three_completes(tmp_path: Path) -> None:
    config = Config(max_steps=3, trace_dir=str(tmp_path / "traces"))
    result = Agent(config, MockBackend()).run("Open the demo folder")
    assert result.status == "completed"
    assert result.actions_executed == 3
    assert result.steps_completed == 3


def test_mock_budget_of_one_stops_after_first_action(tmp_path: Path) -> None:
    config = Config(max_steps=1, trace_dir=str(tmp_path / "traces"))
    result = Agent(config, MockBackend()).run("Open the demo folder")
    assert result.status == "budget_exhausted"
    assert result.actions_executed == 1
    assert result.steps_completed == 1


# ---------------------------------------------------------------------------
# Real-model dry-run loop with scripted responses (no display, no network)
# ---------------------------------------------------------------------------


def test_scripted_dry_run_uses_synthetic_fallback_when_capture_unavailable(tmp_path: Path) -> None:
    plan = plan_json(
        [{"intent": "Click the demo button", "hint": {"action": "click", "x": 0.1, "y": 0.1}}],
        goal="Click the demo button",
    )
    click = decision_json(
        {
            "action": "click",
            "x": 0.1,
            "y": 0.1,
            "button": "left",
            "clicks": 1,
            "reason": "The demo button is visible.",
            "step_complete": True,
        }
    )
    done = decision_json({"action": "done", "reason": "The click was performed; goal is met."})
    backend = ScriptedBackend([plan, click, done], name="scripted")
    events: list[dict] = []

    def no_screen():
        raise ScreenUnavailableError("no display available")

    config = Config(dry_run=True, trace_dir=str(tmp_path / "traces"))
    agent = Agent(config, backend, capture_fn=no_screen, on_event=events.append)
    result = agent.run("Click the demo button")

    assert result.status == "completed"
    assert result.dry_run is True
    assert result.actions_executed == 1
    assert result.steps_completed == 1

    warnings = [event for event in events if event["type"] == "warning"]
    assert len(warnings) == 3  # initial observation + step decision + final verification
    assert all(w["code"] == "screen_unavailable_fallback" for w in warnings)
    assert "no display available" in warnings[0]["message"]

    assert [req.purpose for req in backend.requests] == ["plan", "decide", "decide"]
    plan_req, decide_req, final_req = backend.requests
    assert plan_req.image is not None and plan_req.image.source == "synthetic"
    assert decide_req.image is not None and decide_req.image.source == "synthetic"
    assert decide_req.context["step_index"] == 0
    assert decide_req.context["finalizing"] is False
    assert decide_req.context["step"]["intent"] == "Click the demo button"
    assert final_req.context["finalizing"] is True
    assert final_req.context["step"] is None
    assert "click: dry_run (would click left at (0.1, 0.1)" in final_req.user

    trace = load_trace(result.trace_path)
    assert trace.run_start["mode"] == "dry_run"
    assert trace.run_start["dry_run"] is True
    assert trace.actions[0].pixels == (96, 54)  # 0.1 on a 960x540 synthetic frame
    assert trace.actions[0].status == "dry_run"
    assert trace.actions[0].frame_width == 960 and trace.actions[0].frame_height == 540
    initial_frame = next(e for e in trace.events if e["type"] == "frame")
    assert initial_frame["source"] == "synthetic"
    assert trace.finish is not None and trace.finish["status"] == "completed"


def test_live_mode_capture_failure_records_error_trace(tmp_path: Path) -> None:
    backend = ScriptedBackend([], name="scripted")

    def no_screen():
        raise ScreenUnavailableError("no display available")

    config = Config(dry_run=False, trace_dir=str(tmp_path / "traces"), max_retries=0)
    agent = Agent(config, backend, capture_fn=no_screen)
    with pytest.raises(ScreenUnavailableError, match="no display available"):
        agent.run("Do something")

    trace_files = list((tmp_path / "traces").glob("*.jsonl"))
    assert len(trace_files) == 1
    trace = load_trace(trace_files[0])
    assert trace.run_start["dry_run"] is False
    assert trace.run_start["mode"] == "live"
    assert trace.status == "error"
    assert trace.finish is not None and "no display available" in trace.finish["message"]
    assert trace.actions == ()
    assert [e["type"] for e in trace.events] == ["run_start", "error", "finish"]
    assert backend.requests == []


def test_keyboard_interrupt_during_decision_records_killed_trace(tmp_path: Path) -> None:
    plan = plan_json([{"intent": "Click the button", "hint": {"action": "click", "x": 0.2, "y": 0.2}}])
    backend = ScriptedBackend([plan, lambda _request: (_ for _ in ()).throw(KeyboardInterrupt())], name="scripted")
    events: list[dict] = []
    config = Config(dry_run=True, trace_dir=str(tmp_path / "traces"), max_retries=0)
    agent = Agent(config, backend, capture_fn=synthetic(64, 36), on_event=events.append)

    with pytest.raises(KeyboardInterrupt):
        agent.run("Click the button")

    assert [e["type"] for e in events] == ["run_start", "frame", "plan", "finish"]
    trace = load_trace(next((tmp_path / "traces").glob("*.jsonl")))
    assert trace.status == "killed"
    assert trace.finish is not None
    assert trace.finish["status"] == "killed"
    assert trace.finish["message"] == "interrupted by keyboard"
    assert trace.finish["actions_executed"] == 0


def test_planner_bad_json_exhausts_repairs_and_records_error(tmp_path: Path) -> None:
    backend = ScriptedBackend(["nope", "still nope", "bad again"], name="scripted")
    events: list[dict] = []
    config = Config(dry_run=True, max_retries=2, trace_dir=str(tmp_path / "traces"))
    agent = Agent(config, backend, capture_fn=synthetic(64, 36), on_event=events.append)
    with pytest.raises(ModelFormatError, match="planner could not produce valid JSON after 3 attempt"):
        agent.run("Open the demo folder")

    assert [req.purpose for req in backend.requests] == ["plan", "repair", "repair"]
    repairs = [event for event in events if event["type"] == "model_repair"]
    assert len(repairs) == 2
    assert [r["attempt"] for r in repairs] == [1, 2]
    assert all(r["label"] == "planner" for r in repairs)

    trace = load_trace(next((tmp_path / "traces").glob("*.jsonl")))
    assert trace.status == "error"
    assert trace.finish is not None
    assert "planner could not produce valid JSON after 3 attempt(s)" in trace.finish["message"]
    assert [e["type"] for e in trace.events] == [
        "run_start",
        "frame",
        "model_repair",
        "model_repair",
        "error",
        "finish",
    ]


def test_fastpath_bad_json_is_repaired_within_agent_loop(tmp_path: Path) -> None:
    plan = plan_json([{"intent": "Click the button", "hint": {"action": "click", "x": 0.2, "y": 0.2}}])
    good_click = decision_json(
        {
            "action": "click",
            "x": 0.2,
            "y": 0.2,
            "reason": "Button is visible.",
            "step_complete": True,
        }
    )
    done = decision_json({"action": "done", "reason": "Done."})
    backend = ScriptedBackend([plan, "not json at all", good_click, done], name="scripted")
    events: list[dict] = []
    config = Config(dry_run=True, max_retries=2, trace_dir=str(tmp_path / "traces"))
    result = Agent(
        config, backend, capture_fn=synthetic(64, 36), on_event=events.append
    ).run("Click the button")

    assert result.status == "completed"
    assert result.actions_executed == 1
    assert [req.purpose for req in backend.requests] == ["plan", "decide", "repair", "decide"]
    repair_req = backend.requests[2]
    assert repair_req.image is None
    assert repair_req.context["original_purpose"] == "decide"
    assert repair_req.context["original_context"]["step"]["intent"] == "Click the button"

    repairs = [event for event in events if event["type"] == "model_repair"]
    assert len(repairs) == 1
    assert repairs[0]["label"] == "fast-path"
    trace = load_trace(result.trace_path)
    assert [e["type"] for e in trace.events] == [
        "run_start",
        "frame",
        "plan",
        "model_repair",
        "decision",
        "action",
        "decision",
        "finish",
    ]
    assert trace.status == "completed"


def test_finalizing_corrective_action_then_done(tmp_path: Path) -> None:
    plan = plan_json([{"intent": "Click once", "hint": {"action": "click", "x": 0.2, "y": 0.2}}])
    click = decision_json(
        {"action": "click", "x": 0.2, "y": 0.2, "reason": "Click it.", "step_complete": True}
    )
    corrective = decision_json(
        {"action": "move", "x": 0.25, "y": 0.25, "reason": "Focus the result area.", "step_complete": False}
    )
    done = decision_json({"action": "done", "reason": "Now verified."})
    backend = ScriptedBackend([plan, click, corrective, done], name="scripted")
    config = Config(dry_run=True, trace_dir=str(tmp_path / "traces"))
    result = Agent(config, backend, capture_fn=synthetic(64, 36)).run("Click once")

    assert result.status == "completed"
    assert result.actions_executed == 2
    assert result.steps_completed == 1
    assert [req.purpose for req in backend.requests] == ["plan", "decide", "decide", "decide"]
    assert backend.requests[2].context["finalizing"] is True
    assert backend.requests[3].context["finalizing"] is True
    trace = load_trace(result.trace_path)
    assert [a.finalizing for a in trace.actions] == [False, True]
    assert trace.actions[1].step_index is None
    assert trace.actions[1].action.kind == "move"
    assert trace.actions[1].pixels == (16, 9)  # 0.25 on 64x36 -> round(15.75), round(8.75)
    assert trace.status == "completed"


def test_stalled_when_micro_action_budget_exhausted(tmp_path: Path) -> None:
    plan = plan_json([{"intent": "Click once", "hint": {"action": "click", "x": 0.2, "y": 0.2}}])
    never_complete = decision_json(
        {"action": "click", "x": 0.2, "y": 0.2, "reason": "Trying.", "step_complete": False}
    )
    backend = ScriptedBackend([plan, never_complete], name="scripted")
    config = Config(
        dry_run=True, micro_steps_per_plan_step=1, max_steps=5, trace_dir=str(tmp_path / "traces")
    )
    result = Agent(config, backend, capture_fn=synthetic(64, 36)).run("Click once")
    assert result.status == "stalled"
    assert result.actions_executed == 1
    assert result.steps_completed == 0
    assert "within 1 micro-action(s)" in result.message
    assert len(backend.requests) == 2  # no second decide after the budget is spent
    trace = load_trace(result.trace_path)
    assert trace.status == "stalled"
    assert trace.finish is not None and trace.finish["status"] == "stalled"


# ---------------------------------------------------------------------------
# Live loop with fake driver + fake kill switch (no real input)
# ---------------------------------------------------------------------------


def test_live_kill_switch_stops_before_second_action(tmp_path: Path) -> None:
    plan = plan_json(
        [
            {"intent": "Click first", "hint": {"action": "click", "x": 0.1, "y": 0.1}},
            {"intent": "Click second", "hint": {"action": "click", "x": 0.5, "y": 0.5}},
        ]
    )
    first_click = decision_json(
        {"action": "click", "x": 0.1, "y": 0.1, "reason": "Click the first control.", "step_complete": True}
    )
    backend = ScriptedBackend([plan, first_click], name="scripted")
    driver = FakeDriver()
    # poll 1 (top of loop) False, poll 2 (executor pre-action) False, poll 3 (top of loop) True
    switch = FakeKillSwitch([False, False, True])
    executor_clock = FakeClock()
    executor = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=switch,
        settle_ms=0,
        clock=executor_clock.clock,
        sleeper=executor_clock.sleep,
    )
    agent_clock = FakeClock()
    events: list[dict] = []
    config = Config(dry_run=False, fps=2.0, trace_dir=str(tmp_path / "traces"), max_retries=0)
    agent = Agent(
        config,
        backend,
        executor=executor,
        capture_fn=synthetic(100, 100),
        on_event=events.append,
        clock=agent_clock.clock,
        sleep=agent_clock.sleep,
    )
    result = agent.run("Click two things")

    assert result.status == "killed"
    assert result.dry_run is False
    assert result.actions_executed == 1
    assert result.steps_completed == 1
    assert "kill switch" in result.message
    assert driver.calls == [("click", 10, 10, "left", 1)]
    assert len(backend.requests) == 2  # plan + first decide; no second decide
    assert switch.calls == 3
    # Live cadence: one 0.5s pace sleep after the first action (1 / fps).
    assert agent_clock.sleeps == [0.5]

    trace = load_trace(result.trace_path)
    assert trace.run_start["dry_run"] is False
    assert trace.run_start["mode"] == "live"
    assert trace.status == "killed"
    assert len(trace.actions) == 1
    assert trace.actions[0].status == "executed"
    assert trace.actions[0].pixels == (10, 10)
    assert trace.actions[0].frame_width == 100 and trace.actions[0].frame_height == 100
    assert trace.finish is not None and trace.finish["status"] == "killed"
    assert "kill switch" in trace.finish["message"]
    assert [e["type"] for e in trace.events] == [
        "run_start",
        "frame",
        "plan",
        "decision",
        "action",
        "finish",
    ]


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------


def test_empty_goal_is_rejected_before_creating_a_trace(tmp_path: Path) -> None:
    agent = Agent(Config(trace_dir=str(tmp_path / "traces")), MockBackend())
    for bad in ("", "   ", "\n\t", None):
        with pytest.raises(AgentError, match="Goal must be non-empty"):
            agent.run(bad)  # type: ignore[arg-type]
    assert not (tmp_path / "traces").exists()


def test_explicit_trace_path_is_used(tmp_path: Path) -> None:
    custom = tmp_path / "custom" / "my-run.jsonl"
    result = Agent(Config(trace_dir=str(tmp_path / "ignored")), MockBackend()).run(
        "Open the demo", trace_path=custom
    )
    assert result.trace_path == custom
    assert custom.is_file()
    assert load_trace(custom).status == "completed"
    assert not (tmp_path / "ignored").exists()


def test_downscaled_frame_maps_to_full_resolution_screen_pixels(tmp_path: Path) -> None:
    from sayclick.screen import ScreenFrame
    from sayclick.trace import replay_trace

    # Pretend a 1920x1080 display was downscaled to 1280x720 for the model.
    downscaled = ScreenFrame(
        width=1280,
        height=720,
        image_bytes=b"fake-jpeg-bytes",
        media_type="image/jpeg",
        source="pillow",
        original_width=1920,
        original_height=1080,
    )
    plan = plan_json(
        [{"intent": "Click the center", "hint": {"action": "click", "x": 0.5, "y": 0.5}}],
        goal="Click center",
    )
    center_click = decision_json(
        {"action": "click", "x": 0.5, "y": 0.5, "reason": "Click the center.", "step_complete": True}
    )
    done = decision_json({"action": "done", "reason": "Center clicked."})

    # Dry-run: pixels are validated in the full-resolution coordinate space.
    backend = ScriptedBackend([plan, center_click, done], name="scripted")
    config = Config(dry_run=True, trace_dir=str(tmp_path / "traces"))
    result = Agent(config, backend, capture_fn=lambda: downscaled).run("Click center")
    assert result.status == "completed"
    assert "downscaled from 1920x1080" in backend.requests[0].user
    trace = load_trace(result.trace_path)
    assert trace.actions[0].pixels == (960, 540)  # NOT (640, 360) from the downscaled frame
    assert (trace.actions[0].frame_width, trace.actions[0].frame_height) == (1920, 1080)
    action_event = next(e for e in trace.events if e["type"] == "action")
    assert action_event["frame"] == {
        "width": 1920,
        "height": 1080,
        "source": "pillow",
        "capture_width": 1280,
        "capture_height": 720,
    }
    decision_event = next(e for e in trace.events if e["type"] == "decision")
    assert decision_event["frame"]["width"] == 1920 and decision_event["frame"]["height"] == 1080
    replay = replay_trace(result.trace_path)
    assert replay.steps[0].would == "would click left at (0.5, 0.5) -> pixel (960, 540)"

    # Live: the fake driver receives full-resolution pixels, not downscaled ones.
    live_backend = ScriptedBackend([plan, center_click], name="scripted")
    driver = FakeDriver()
    switch = FakeKillSwitch([False, False, True])
    executor_clock = FakeClock()
    executor = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=switch,
        settle_ms=0,
        clock=executor_clock.clock,
        sleeper=executor_clock.sleep,
    )
    live_clock = FakeClock()
    live_config = Config(dry_run=False, fps=10.0, max_retries=0, trace_dir=str(tmp_path / "live"))
    live_agent = Agent(
        live_config,
        live_backend,
        executor=executor,
        capture_fn=lambda: downscaled,
        clock=live_clock.clock,
        sleep=live_clock.sleep,
    )
    live_result = live_agent.run("Click center")
    assert live_result.status == "killed"
    assert live_result.actions_executed == 1
    assert driver.calls == [("click", 960, 540, "left", 1)]
    live_trace = load_trace(live_result.trace_path)
    assert live_trace.actions[0].pixels == (960, 540)
    assert live_trace.actions[0].status == "executed"
    assert live_clock.sleeps == [0.1]  # 1 / fps pacing
