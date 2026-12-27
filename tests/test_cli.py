"""CLI tests for doctor, run, plan, replay, and voice commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sayclick import cli
from sayclick.agent import RunResult
from sayclick.errors import MissingDependencyError
from sayclick.trace import load_trace


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def trace_files(directory: Path) -> list[Path]:
    return sorted(directory.glob("*.jsonl")) if directory.is_dir() else []


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


def test_run_mock_defaults_to_dry_run_and_writes_trace(workdir: Path, capsys) -> None:
    code = cli.main(["run", "Open the demo folder", "--mock"])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    out = captured.out
    assert "[start] backend=mock | mode=mock | dry-run=yes | planner=mock-planner | fast=mock-fast" in out
    assert "[frame] 960x540 via synthetic" in out
    assert "[plan] 3 step(s) - Simulated 3-step desktop task (mock backend, dry-run only)." in out
    assert "1. Hover the demo folder icon  [hint: move (0.42, 0.36)]" in out
    assert "[step 1/3] decide: move (0.42, 0.36) - Simulated fast-path:" in out
    assert "[DRY-RUN] would move pointer to (0.42, 0.36) -> pixel (403, 194)" in out
    assert "[DRY-RUN] would click left at (0.42, 0.36) -> pixel (403, 194)" in out
    assert "[DRY-RUN] would scroll down 3 at (0.55, 0.62) -> pixel (527, 334)" in out
    assert "[final check] fast-path -> done - All planned steps are complete" in out
    assert "[finish] completed - 3 action(s), 3 step(s)," in out
    assert "trace: " in out

    files = trace_files(workdir / "traces")
    assert len(files) == 1
    assert files[0].name in out
    assert str(Path("traces") / files[0].name) in out
    trace = load_trace(files[0])
    assert trace.goal == "Open the demo folder"
    assert trace.backend == "mock"
    assert trace.dry_run is True
    assert trace.run_start["mode"] == "mock"
    assert trace.status == "completed"
    assert len(trace.actions) == 3
    assert [a.pixels for a in trace.actions] == [(403, 194), (403, 194), (527, 334)]


def test_run_default_config_is_mock_and_dry_run(workdir: Path, capsys) -> None:
    code = cli.main(["run", "Open the demo folder"])
    out = capsys.readouterr().out
    assert code == 0
    assert "backend=mock" in out
    assert "dry-run=yes" in out


def test_run_mock_with_dry_run_flag(workdir: Path, capsys) -> None:
    code = cli.main(["run", "Open the demo folder", "--mock", "--dry-run"])
    out = capsys.readouterr().out
    assert code == 0
    assert "dry-run=yes" in out
    assert out.count("[DRY-RUN]") == 3


def test_run_live_with_mock_is_forced_to_dry_run_with_note(workdir: Path, capsys) -> None:
    code = cli.main(["run", "Open the demo folder", "--mock", "--live"])
    captured = capsys.readouterr()
    assert code == 0
    assert "note: the mock backend always runs in dry-run simulation; --live is ignored." in captured.err
    assert "dry-run=yes" in captured.out
    trace = load_trace(trace_files(workdir / "traces")[0])
    assert trace.dry_run is True and trace.run_start["mode"] == "mock"


def test_run_mock_and_conflicting_backend_is_clean_error(workdir: Path, capsys) -> None:
    code = cli.main(["run", "Open the demo", "--mock", "--backend", "openai"])
    captured = capsys.readouterr()
    assert code == 2
    assert "use either --mock or --backend" in captured.err
    assert "Traceback" not in captured.err
    assert not (workdir / "traces").exists()


def test_run_dry_run_and_live_are_mutually_exclusive(workdir: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["run", "Open the demo", "--dry-run", "--live"])
    assert excinfo.value.code == 2


def test_run_budget_exhausted_exit_code_and_stderr(workdir: Path, capsys) -> None:
    code = cli.main(["run", "Open the demo folder", "--mock", "--max-steps", "2"])
    captured = capsys.readouterr()
    assert code == 1
    assert "[finish] budget_exhausted - 2 action(s), 2 step(s)" in captured.out
    assert "goal not completed (max-step budget of 2 action(s) reached before completion)" in captured.err
    trace = load_trace(trace_files(workdir / "traces")[0])
    assert trace.status == "budget_exhausted"
    assert len(trace.actions) == 2


def test_run_max_steps_validation(workdir: Path, capsys) -> None:
    for bad in ("0", "201"):
        code = cli.main(["run", "Open the demo", "--mock", "--max-steps", bad])
        captured = capsys.readouterr()
        assert code == 2
        assert "--max-steps must be between 1 and 200" in captured.err
    assert not (workdir / "traces").exists()


def test_run_missing_api_key_is_clean_and_creates_no_trace(workdir: Path, capsys) -> None:
    code = cli.main(["run", "Open the demo", "--backend", "openai"])
    captured = capsys.readouterr()
    assert code == 2
    assert "sayclick: error: Missing API key for backend 'openai'." in captured.err
    assert "OPENAI_API_KEY" in captured.err
    assert "Traceback" not in captured.err
    assert not (workdir / "traces").exists()

    code = cli.main(["run", "Open the demo", "--backend", "anthropic"])
    captured = capsys.readouterr()
    assert code == 2
    assert "ANTHROPIC_API_KEY" in captured.err
    assert not (workdir / "traces").exists()


def test_run_explicit_trace_path(workdir: Path, capsys) -> None:
    target = workdir / "out" / "custom.jsonl"
    code = cli.main(["run", "Open the demo", "--mock", "--trace", str(target)])
    captured = capsys.readouterr()
    assert code == 0
    assert target.is_file()
    assert f"trace: {target}" in captured.out
    assert not (workdir / "traces").exists()
    assert load_trace(target).goal == "Open the demo"


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------


def test_plan_text_only_no_trace(workdir: Path, capsys) -> None:
    code = cli.main(["plan", "Open the demo folder", "--mock"])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    out = captured.out
    assert out.startswith("Plan (mock, planner=mock-planner, 3 step(s), text-only)")
    assert "Goal: Open the demo folder" in out
    assert "Summary: Simulated 3-step desktop task" in out
    assert "Success criteria:" in out
    assert "1. Hover the demo folder icon  [hint: move (0.42, 0.36)]" in out
    assert "2. Click the demo folder icon  [hint: click left (0.42, 0.36)]" in out
    assert "3. Scroll the file list to verify the result  [hint: scroll down 3 (0.55, 0.62)]" in out
    assert not (workdir / "traces").exists()


def test_plan_json_output(workdir: Path, capsys) -> None:
    code = cli.main(["plan", "Open the demo folder", "--mock", "--json"])
    captured = capsys.readouterr()
    assert code == 0
    data = json.loads(captured.out)
    assert data["goal"] == "Open the demo folder"
    assert len(data["steps"]) == 3
    assert data["steps"][0] == {
        "intent": "Hover the demo folder icon",
        "hint": {"action": "move", "x": 0.42, "y": 0.36},
    }
    assert len(data["success_criteria"]) == 2
    assert not (workdir / "traces").exists()


def test_plan_missing_api_key_is_clean(workdir: Path, capsys) -> None:
    code = cli.main(["plan", "Open the demo", "--backend", "openai"])
    captured = capsys.readouterr()
    assert code == 2
    assert "Missing API key for backend 'openai'" in captured.err
    assert "Traceback" not in captured.err

    with pytest.raises(SystemExit) as excinfo:
        cli.main(["plan", "Open the demo", "--backend", "gemini"])
    assert excinfo.value.code == 2


# ---------------------------------------------------------------------------
# replay
# ---------------------------------------------------------------------------


def test_replay_cli_after_mock_run(workdir: Path, capsys) -> None:
    trace_path = workdir / "custom.jsonl"
    assert cli.main(["run", "Open the demo", "--mock", "--trace", str(trace_path)]) == 0
    capsys.readouterr()

    code = cli.main(["replay", "custom.jsonl"])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    out = captured.out
    assert "Replay (dry-run) - custom.jsonl" in out
    assert "Goal: Open the demo" in out
    assert "Run: backend=mock | recorded dry_run=yes | recorded status=completed" in out
    assert "Plan: 3 step(s) - Simulated 3-step desktop task" in out
    assert "[step 1] DRY-RUN: would move pointer to (0.42, 0.36) -> pixel (403, 194)" in out
    assert "[step 2] DRY-RUN: would click left at (0.42, 0.36) -> pixel (403, 194)" in out
    assert "[step 3] DRY-RUN: would scroll down 3 at (0.55, 0.62) -> pixel (527, 334)" in out
    assert "Recorded finish: completed | actions=3" in out
    assert "Replay OK - 3 action(s) validated as dry-run, 0 skipped. Nothing was executed." in out

    code = cli.main(["replay", "custom.jsonl", "--json"])
    captured = capsys.readouterr()
    assert code == 0
    data = json.loads(captured.out)
    assert data["replayed_count"] == 3
    assert data["skipped_count"] == 0
    assert data["steps"][0]["would"] == "would move pointer to (0.42, 0.36) -> pixel (403, 194)"
    assert data["trace"] == "custom.jsonl"


def test_replay_cli_errors_are_clean(workdir: Path, capsys) -> None:
    code = cli.main(["replay", "nope.jsonl"])
    captured = capsys.readouterr()
    assert code == 2
    assert "Trace file not found: nope.jsonl" in captured.err
    assert "Traceback" not in captured.err

    bad = workdir / "bad.jsonl"
    bad.write_text('{"type": "plan"}\n', encoding="utf-8")
    code = cli.main(["replay", str(bad)])
    captured = capsys.readouterr()
    assert code == 2
    assert "first event must be 'run_start'" in captured.err


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------


def test_doctor_mock_default_passes(workdir: Path, capsys) -> None:
    code = cli.main(["doctor"])
    captured = capsys.readouterr()
    assert code == 0
    out = captured.out
    assert captured.err == ""
    assert "sayclick doctor (v0.1.0)" in out
    assert "PASS  python" in out
    assert "PASS  config" in out
    assert "model config" in out and "backend=mock" in out
    assert "screen" in out and "audio" in out and "input driver" in out and "voice extras" in out
    assert "0 failures." in out
    assert not (workdir / "traces").exists()


def test_doctor_reports_missing_key_as_failure(
    workdir: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAYCLICK_BACKEND", "openai")
    code = cli.main(["doctor"])
    captured = capsys.readouterr()
    assert code == 1
    assert "FAIL  model config" in captured.out
    assert "Missing API key for backend 'openai'" in captured.out
    assert "failure(s)" in captured.out

    monkeypatch.setenv("OPENAI_API_KEY", "sk-super-secret")
    code = cli.main(["doctor"])
    captured = capsys.readouterr()
    assert code == 0
    assert "PASS  model config" in captured.out
    assert "API key present via OPENAI_API_KEY" in captured.out
    assert "sk-super-secret" not in captured.out


def test_doctor_invalid_config_returns_clean_error(workdir: Path, capsys) -> None:
    (workdir / "sayclick.toml").write_text("[model\nbackend = 1\n", encoding="utf-8")
    code = cli.main(["doctor"])
    captured = capsys.readouterr()
    assert code == 2
    assert "sayclick: error: Invalid TOML" in captured.err
    assert "Traceback" not in captured.err


# ---------------------------------------------------------------------------
# config flag positions
# ---------------------------------------------------------------------------


def test_config_flag_before_and_after_subcommand(workdir: Path, capsys) -> None:
    cfg = workdir / "my.toml"
    cfg.write_text('[agent]\nmax_steps = 2\ntrace_dir = "custom-traces"\n', encoding="utf-8")

    code = cli.main(["--config", str(cfg), "run", "Open the demo"])
    captured = capsys.readouterr()
    assert code == 1
    assert "[finish] budget_exhausted" in captured.out
    assert len(trace_files(workdir / "custom-traces")) == 1
    assert not (workdir / "traces").exists()

    code = cli.main(["run", "--config", str(cfg), "--mock", "Open the demo"])
    captured = capsys.readouterr()
    assert code == 1
    assert "[finish] budget_exhausted" in captured.out
    assert len(trace_files(workdir / "custom-traces")) == 2


def test_config_dry_run_false_is_still_overridden_by_mock(workdir: Path, capsys) -> None:
    cfg = workdir / "live.toml"
    cfg.write_text('[model]\nbackend = "mock"\n[agent]\ndry_run = false\n', encoding="utf-8")
    code = cli.main(["--config", str(cfg), "run", "Open the demo"])
    captured = capsys.readouterr()
    assert code == 0
    assert "dry-run=yes" in captured.out
    trace = load_trace(trace_files(workdir / "traces")[0])
    assert trace.dry_run is True


def test_env_config_path_is_used(workdir: Path, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = workdir / "env.toml"
    cfg.write_text('[agent]\ntrace_dir = "env-traces"\nmax_steps = 3\n', encoding="utf-8")
    monkeypatch.setenv("SAYCLICK_CONFIG", str(cfg))
    code = cli.main(["run", "Open the demo"])
    out = capsys.readouterr().out
    assert code == 0
    assert len(trace_files(workdir / "env-traces")) == 1
    assert "[finish] completed - 3 action(s)" in out


# ---------------------------------------------------------------------------
# voice
# ---------------------------------------------------------------------------


def test_voice_command_transcribes_then_runs(
    workdir: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[float, str]] = []

    def fake_listen(seconds: float, whisper_model: str) -> str:
        calls.append((seconds, whisper_model))
        return "open the demo folder"

    monkeypatch.setattr(cli, "listen", fake_listen)
    code = cli.main(["voice", "--mock", "--seconds", "2.5", "--whisper-model", "tiny"])
    captured = capsys.readouterr()
    assert code == 0
    assert calls == [(2.5, "tiny")]
    assert '[voice] Heard: "open the demo folder"' in captured.out
    assert "[plan] 3 step(s)" in captured.out
    assert "[finish] completed - 3 action(s)" in captured.out
    trace = load_trace(trace_files(workdir / "traces")[0])
    assert trace.goal == "open the demo folder"
    assert trace.dry_run is True


def test_voice_missing_dependencies_is_clean(
    workdir: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(seconds: float, whisper_model: str) -> str:
        raise MissingDependencyError('Voice input needs optional dependencies (sounddevice). Install: pip install "sayclick[voice]".')

    monkeypatch.setattr(cli, "listen", missing)
    code = cli.main(["voice", "--mock"])
    captured = capsys.readouterr()
    assert code == 2
    assert "Voice input needs optional dependencies" in captured.err
    assert "Traceback" not in captured.err
    assert not (workdir / "traces").exists()


def test_voice_rejects_bad_duration_before_any_device_or_dependency(
    workdir: Path, capsys
) -> None:
    # Real listen(): duration validation happens before dependency/device checks.
    code = cli.main(["voice", "--mock", "--seconds", "0"])
    captured = capsys.readouterr()
    assert code == 2
    assert "Recording duration must be between 0.5 and 60 seconds." in captured.err
    assert not (workdir / "traces").exists()


def test_voice_missing_api_key_fails_before_listening(
    workdir: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    called: list[bool] = []

    def fake_listen(seconds: float, whisper_model: str) -> str:
        called.append(True)
        return "never reached"

    monkeypatch.setattr(cli, "listen", fake_listen)
    code = cli.main(["voice", "--backend", "openai"])
    captured = capsys.readouterr()
    assert code == 2
    assert called == []  # fail fast before recording audio
    assert "Missing API key for backend 'openai'" in captured.err


# ---------------------------------------------------------------------------
# Miscellaneous CLI formatting
# ---------------------------------------------------------------------------


def test_format_event_lines_for_all_event_types() -> None:
    assert cli.format_event_lines({"type": "unknown"}) == []
    assert cli.format_event_lines({"type": "frame", "stage": "step_1"}) == []
    warning = cli.format_event_lines({"type": "warning", "message": "heads up"})
    assert warning == ["[warn] heads up"]
    error = cli.format_event_lines({"type": "error", "message": "broke"})
    assert error == ["[error] broke"]
    repair = cli.format_event_lines(
        {"type": "model_repair", "attempt": 1, "max_attempts": 3, "label": "planner", "error": "bad JSON"}
    )
    assert repair == ["[repair 1/3] planner: bad JSON - retrying with a repair prompt"]
    executed = cli.format_event_lines(
        {"type": "action", "status": "executed", "detail": "click left", "driver": "pyautogui", "duration_ms": 12.6}
    )
    assert executed == ["[action] click left (driver=pyautogui, 13 ms)"]
    killed = cli.format_event_lines({"type": "action", "status": "killed", "detail": "kill switch engaged"})
    assert killed == ["[killed] kill switch engaged"]
    other = cli.format_event_lines({"type": "action", "status": "weird", "detail": "x"})
    assert other == ["[action:weird] x"]
    finish = cli.format_event_lines(
        {"type": "finish", "status": "completed", "actions_executed": 3, "steps_completed": 3, "elapsed_ms": 1234.0, "trace": "t.jsonl"}
    )
    assert finish == ["[finish] completed - 3 action(s), 3 step(s), 1.23s | trace: t.jsonl"]
    done = cli.format_event_lines(
        {"type": "decision", "phase": "step", "step_index": 0, "total_steps": 2, "action": {"action": "done", "reason": "ok"}}
    )
    assert done == ["[step 1/2] decide: done - ok"]

def test_format_event_lines_tolerate_malformed_numeric_and_step_fields() -> None:
    frame = cli.format_event_lines(
        {"type": "frame", "stage": "initial", "bytes": "oops", "width": 640, "height": 480, "source": "synthetic"}
    )
    assert frame == ["[frame] 640x480 via synthetic (0.0 KB, image)"]
    executed = cli.format_event_lines(
        {"type": "action", "status": "executed", "detail": "click left", "duration_ms": "oops"}
    )
    assert executed == ["[action] click left (driver=?, 0 ms)"]
    finish = cli.format_event_lines(
        {"type": "finish", "status": "completed", "actions_executed": 1, "steps_completed": 1, "elapsed_ms": None, "trace": "t.jsonl"}
    )
    assert finish == ["[finish] completed - 1 action(s), 1 step(s), 0.00s | trace: t.jsonl"]
    plan = cli.format_event_lines(
        {
            "type": "plan",
            "summary": "Do it",
            "steps": [
                {"intent": "Open app"},
                "not a step",
                {"intent": "Click ok", "hint": {"action": "click", "x": 0.5, "y": 0.5}},
            ],
        }
    )
    assert plan == [
        "[plan] 3 step(s) - Do it",
        "  1. Open app",
        "  3. Click ok  [hint: click left (0.5, 0.5)]",
    ]


def test_action_brief_for_all_action_types() -> None:
    assert cli._action_brief({"action": "move", "x": 0.5, "y": 0.25}) == "move (0.5, 0.25)"
    assert cli._action_brief({"action": "click", "x": 0.5, "y": 0.25, "clicks": 2, "button": "right"}) == "click right x2 (0.5, 0.25)"
    assert cli._action_brief({"action": "scroll", "x": 0.5, "y": 0.25, "direction": "down", "amount": 3}) == "scroll down 3 (0.5, 0.25)"
    assert cli._action_brief({"action": "wait", "seconds": 1.5}) == "wait 1.5s"
    assert cli._action_brief({"action": "type", "text": "hello"}) == 'type "hello"'
    assert cli._action_brief({"action": "key", "key": "ctrl+l"}) == "press ctrl+l"
    assert cli._action_brief({"action": "done"}) == "done"
    assert cli._action_brief({"action": "mystery"}) == "mystery"
    assert cli._action_brief({}) == "?"
    assert cli._action_brief({"action": "move", "x": True, "y": "bad"}) == "move (?, ?)"
    long_text = cli._action_brief({"action": "type", "text": "a" * 100})
    assert long_text.endswith('..."')


def test_version_flag(capsys) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--version"])
    assert excinfo.value.code == 0
    assert "sayclick 0.1.0" in capsys.readouterr().out

def _fake_run_result(status: str, message: str = "") -> RunResult:
    return RunResult(
        status=status,
        goal="Open the demo",
        backend="mock",
        dry_run=True,
        plan=None,
        actions_executed=1,
        steps_completed=0,
        trace_path=Path("traces") / "run.jsonl",
        elapsed_ms=1.0,
        message=message,
    )

@pytest.mark.parametrize(
    ("status", "message", "expected_code"),
    [
        ("killed", "kill switch pressed", cli.EXIT_KILLED),
        ("stalled", "no progress for 3 steps", cli.EXIT_INCOMPLETE),
        ("error", "backend crashed", cli.EXIT_INCOMPLETE),
    ],
)
def test_run_reports_non_success_statuses_with_distinct_messages(
    workdir: Path,
    capsys,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
    message: str,
    expected_code: int,
) -> None:
    class FakeAgent:
        def __init__(self, config, backend, on_event=None) -> None:
            pass

        def run(self, goal: str, *, trace_path=None) -> RunResult:
            assert goal == "Open the demo"
            return _fake_run_result(status, message)

    monkeypatch.setattr(cli, "Agent", FakeAgent)
    code = cli.main(["run", "Open the demo", "--mock"])
    captured = capsys.readouterr()
    trace = Path("traces") / "run.jsonl"
    if status == "killed":
        expected = f"sayclick: stopped by kill switch ({message}); trace: {trace}"
    elif status == "stalled":
        expected = f"sayclick: {message}; trace: {trace}"
    else:
        expected = f"sayclick: run ended with status {status}; trace: {trace}"
    assert code == expected_code
    assert expected in captured.err
    assert captured.out == ""

def test_run_keyboard_interrupt_prints_notice_and_returns_interrupted_code(
    workdir: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    class InterruptingAgent:
        def __init__(self, config, backend, on_event=None) -> None:
            pass

        def run(self, goal: str, *, trace_path=None) -> RunResult:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "Agent", InterruptingAgent)
    code = cli.main(["run", "Open the demo", "--mock"])
    captured = capsys.readouterr()
    assert code == cli.EXIT_INTERRUPTED
    assert captured.err == "\nsayclick: interrupted\n"
