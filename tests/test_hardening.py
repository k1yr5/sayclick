"""Regression tests for the QA T01-3 hardening findings (BUG-1 .. BUG-10)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import FakeDriver, ScriptedBackend, server_base
from sayclick import cli
from sayclick.actions import (
    MAX_FRAME_DIMENSION,
    Action,
    parse_action,
    resolve_pixel,
)
from sayclick.agent import Agent
from sayclick.backends import MockBackend, create_backend
from sayclick.backends.base import ChatRequest
from sayclick.backends.http import HttpClient, _extract_error_message
from sayclick.config import (
    Config,
    _validate_url,
    is_loopback_url,
    load_config,
    resolve_api_key,
)
from sayclick.errors import (
    ActionValidationError,
    AgentError,
    BackendAuthError,
    BackendError,
    ConfigError,
    ModelFormatError,
    SayClickError,
    SchemaError,
    TraceError,
)
from sayclick.executor import ActionExecutor
from sayclick.fastpath import parse_decision
from sayclick.parsing import extract_json_object
from sayclick.planner import parse_plan
from sayclick.screen import make_synthetic_frame
from sayclick.trace import TraceWriter, load_trace, replay_trace

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
RUN_START = '{"type": "run_start", "goal": "g", "backend": "mock", "dry_run": true}'


def _plan_one_step() -> str:
    return json.dumps(
        {
            "goal": "g",
            "summary": "s",
            "success_criteria": ["c"],
            "steps": [{"intent": "move", "hint": {"action": "move", "x": 0.5, "y": 0.5}}],
        }
    )


def _synthetic_capture():
    return lambda: make_synthetic_frame(64, 36)


# ---------------------------------------------------------------------------
# BUG-1: huge JSON integers / frame dimensions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "match"),
    [
        ({"action": "move", "x": 10**400, "y": 0.5, "reason": "r"}, "finite number"),
        ({"action": "click", "x": 0.5, "y": -(10**400), "reason": "r"}, "finite number"),
        ({"action": "wait", "seconds": 10**400, "reason": "r"}, "seconds must be a number"),
        (
            {"action": "scroll", "x": 10**400, "y": 0.5, "direction": "down", "amount": 1, "reason": "r"},
            "finite number",
        ),
    ],
)
def test_bug1_huge_json_int_is_schema_error(data, match: str) -> None:
    with pytest.raises(ActionValidationError, match=match):
        parse_action(data, require_reason=True)


def test_bug1_huge_int_raw_json_text_is_schema_error() -> None:
    raw = '{"action":"move","x":' + "9" * 400 + ',"y":0.5,"reason":"r"}'
    with pytest.raises(SchemaError):
        parse_decision(raw)
    raw_wait = '{"action":"wait","seconds":' + "9" * 400 + ',"reason":"r"}'
    with pytest.raises(SchemaError):
        parse_decision(raw_wait)


@pytest.mark.parametrize("frame", [(10**400, 1080), (1080, 10**400), (10**400, 10**400)])
def test_bug1_huge_frame_dimension_is_validation_error(frame) -> None:
    with pytest.raises(ActionValidationError):
        resolve_pixel(Action(kind="move", x=0.5, y=0.5), *frame)


def test_bug1_frame_dimension_upper_bound_is_enforced_and_max_still_works() -> None:
    with pytest.raises(ActionValidationError, match="too large"):
        resolve_pixel(Action(kind="move", x=0.5, y=0.5), MAX_FRAME_DIMENSION + 1, 100)
    px, py = resolve_pixel(Action(kind="move", x=1.0, y=1.0), MAX_FRAME_DIMENSION, 1080)
    assert (px, py) == (MAX_FRAME_DIMENSION - 1, 1079)


@pytest.mark.parametrize(
    ("body", "match"),
    [
        (
            RUN_START
            + '\n{"type":"action","action":{"action":"move","x":'
            + "9" * 400
            + ',"y":0.5},"frame":{"width":100,"height":100},"status":"dry_run"}\n',
            "invalid recorded action",
        ),
        (
            RUN_START
            + '\n{"type":"action","action":{"action":"move","x":0.5,"y":0.5},"frame":{"width":'
            + "9" * 400
            + ',"height":100},"status":"dry_run"}\n',
            "frame.width",
        ),
        (
            '{"type":"run_start","frame":{"width":'
            + "9" * 400
            + ',"height":100}}\n{"type":"action","action":{"action":"move","x":0.5,"y":0.5},"status":"dry_run"}\n',
            "frame.width",
        ),
    ],
    ids=["action-x", "action-frame-width", "run-start-frame-width"],
)
def test_bug1_huge_int_in_trace_is_clean_trace_error(tmp_path: Path, body: str, match: str) -> None:
    path = tmp_path / "huge.jsonl"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(TraceError, match=match):
        load_trace(path)


def test_bug1_agent_repairs_huge_int_decision_then_clean_error(tmp_path: Path) -> None:
    backend = ScriptedBackend(
        [_plan_one_step(), '{"action":"move","x":' + "9" * 400 + ',"y":0.5,"reason":"r"}'],
        name="scripted",
    )
    config = Config(dry_run=True, max_retries=0, trace_dir=str(tmp_path / "traces"))
    agent = Agent(config, backend, capture_fn=_synthetic_capture())
    with pytest.raises(ModelFormatError, match="fast-path could not produce valid JSON"):
        agent.run("go")
    trace = load_trace(next((tmp_path / "traces").glob("*.jsonl")))
    assert trace.status == "error"


# ---------------------------------------------------------------------------
# BUG-2: deeply nested JSON
# ---------------------------------------------------------------------------


def test_bug2_deeply_nested_model_json_is_schema_error() -> None:
    deep = '{"a":' * 3000 + "1" + "}" * 3000
    with pytest.raises(SchemaError):
        parse_decision(deep)
    with pytest.raises(SchemaError):
        parse_plan(deep)


def test_bug2_deeply_nested_http_bodies_are_backend_errors(http_server) -> None:
    deep = '{"a":' * 3000 + "1" + "}" * 3000
    http_server.responses.extend([(200, deep), (500, deep), (200, "[" * 4000 + "]" * 4000)])
    client = HttpClient(timeout_s=5, max_retries=0, backoff_s=0)
    url = server_base(http_server) + "/v1/chat/completions"
    for _ in range(3):
        with pytest.raises(BackendError):
            client.post_json(url, {"a": 1}, backend_label="openai")


def test_bug2_extract_error_message_tolerates_deep_json() -> None:
    deep = ('{"a":' * 3000 + "1" + "}" * 3000).encode("utf-8")
    message = _extract_error_message(deep)
    assert isinstance(message, str) and message
    assert len(message) <= 300


def test_bug2_deeply_nested_trace_line_is_clean_trace_error(tmp_path: Path) -> None:
    path = tmp_path / "deep.jsonl"
    path.write_text(RUN_START + "\n" + "[" * 5000 + "]" * 5000 + "\n", encoding="utf-8")
    with pytest.raises(TraceError, match="invalid JSON"):
        load_trace(path)


# ---------------------------------------------------------------------------
# BUG-3: lone surrogates in goals, model output, and traces
# ---------------------------------------------------------------------------


def test_bug3_surrogate_goal_raises_clean_error_before_trace(tmp_path: Path) -> None:
    trace = tmp_path / "surrogate.jsonl"
    with pytest.raises(AgentError, match="surrogate"):
        Agent(Config(), MockBackend()).run("open \ud800 folder", trace_path=trace)
    assert not trace.exists()


def test_bug3_surrogate_model_strings_are_schema_errors() -> None:
    # JSON escapes decode \ud800 to a lone surrogate code point.
    bad_text = '{"action":"type","text":"\\ud800","reason":"r","step_complete":true}'
    with pytest.raises(SchemaError, match="surrogate"):
        parse_decision(bad_text)
    bad_reason = '{"action":"move","x":0.5,"y":0.5,"reason":"bad \\udfff","step_complete":true}'
    with pytest.raises(SchemaError, match="surrogate"):
        parse_decision(bad_reason)
    bad_key = '{"action":"key","key":"ctrl+\\ud800","reason":"r","step_complete":true}'
    with pytest.raises(SchemaError, match="surrogate"):
        parse_decision(bad_key)
    bad_plan = json.dumps(
        {
            "goal": "g",
            "summary": "bad \ud800 summary",
            "success_criteria": ["ok"],
            "steps": [{"intent": "i"}],
        }
    )
    with pytest.raises(SchemaError, match="surrogate"):
        parse_plan(bad_plan)
    bad_hint = json.dumps(
        {
            "goal": "g",
            "summary": "s",
            "steps": [{"intent": "i", "hint": {"action": "type", "text": "x\ud800"}}],
        }
    )
    with pytest.raises(SchemaError, match="surrogate"):
        parse_plan(bad_hint)


def test_bug3_valid_surrogate_pair_emoji_is_still_accepted() -> None:
    action = parse_decision('{"action":"type","text":"\\ud83d\\ude00","reason":"r","step_complete":true}')
    assert action.text == "\U0001f600"


def test_bug3_agent_repairs_surrogate_model_output_without_trace_crash(tmp_path: Path) -> None:
    # Raw unpaired surrogate in the backend response must not crash trace writing,
    # JSON payload encoding for the repair request, or the repair loop itself.
    bad_raw = '{"action":"type","text":"' + "\ud800" + '","reason":"r","step_complete":true}'
    good_move = json.dumps(
        {"action": "move", "x": 0.5, "y": 0.5, "reason": "fixed", "step_complete": True}
    )
    done = json.dumps({"action": "done", "reason": "done"})
    backend = ScriptedBackend([_plan_one_step(), bad_raw, good_move, done], name="scripted")
    config = Config(dry_run=True, max_retries=1, trace_dir=str(tmp_path / "traces"))
    result = Agent(config, backend, capture_fn=_synthetic_capture()).run("click it")
    assert result.status == "completed"
    assert result.actions_executed == 1
    assert [req.purpose for req in backend.requests] == ["plan", "decide", "repair", "decide"]
    assert "surrogate" in backend.requests[2].user

    trace_text = result.trace_path.read_text(encoding="utf-8")
    assert "ud800" in trace_text
    trace = load_trace(result.trace_path)
    assert trace.status == "completed"
    assert trace.actions[0].action.kind == "move"
    assert any(e["type"] == "model_repair" for e in trace.events)


def test_bug3_trace_writer_handles_lone_surrogate_and_keeps_utf8(tmp_path: Path) -> None:
    path = tmp_path / "surrogate-event.jsonl"
    with TraceWriter(path) as writer:
        writer.write("note", text="bad \ud800 char", emoji="\U0001f389")
    raw = path.read_bytes()
    assert b"\\ud800" in raw  # written as a JSON escape, not a raw UTF-8 surrogate
    assert "\U0001f389".encode("utf-8") in raw  # valid non-ASCII stays lossless UTF-8
    decoded = json.loads(raw.decode("utf-8").splitlines()[0])
    assert decoded["emoji"] == "\U0001f389"


# ---------------------------------------------------------------------------
# BUG-4: emoji/RTL CLI output on redirected stdout (simulated with cp1254)
# ---------------------------------------------------------------------------


def _clean_subprocess_env(encoding: str = "cp1254") -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("SAYCLICK_")
        and k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OLLAMA_API_KEY", "PYTHONUTF8", "PYTHONIOENCODING")
    }
    env["PYTHONPATH"] = str(SRC_DIR)
    env["PYTHONIOENCODING"] = encoding
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "sayclick", *args],
        cwd=str(cwd),
        env=_clean_subprocess_env(),
        capture_output=True,
        timeout=60,
    )


def test_bug4_plan_and_replay_unicode_on_non_utf8_redirected_stdout(tmp_path: Path) -> None:
    goal = "Café 🎉 مرحبا plan"
    for extra in ([], ["--json"]):
        result = _run_cli("plan", "--mock", goal, *extra, cwd=tmp_path)
        stdout = result.stdout.decode("utf-8")
        stderr = result.stderr.decode("utf-8")
        assert result.returncode == 0, stderr
        assert "Traceback" not in stdout + stderr
        assert "🎉" in stdout
        if extra:
            assert json.loads(stdout)["goal"] == goal

    trace = tmp_path / "emoji-trace.jsonl"
    goal = "🎉 مرحبا goal — فتح المجلد"
    run = _run_cli("run", goal, "--mock", "--trace", str(trace), cwd=tmp_path)
    assert run.returncode == 0, run.stderr.decode("utf-8")
    assert "Traceback" not in run.stderr.decode("utf-8")

    replay = _run_cli("replay", str(trace), cwd=tmp_path)
    replay_out = replay.stdout.decode("utf-8")
    assert replay.returncode == 0, replay.stderr.decode("utf-8")
    assert "🎉" in replay_out and "Traceback" not in replay_out

    replay_json = _run_cli("replay", str(trace), "--json", cwd=tmp_path)
    replay_json_out = replay_json.stdout.decode("utf-8")
    assert replay_json.returncode == 0, replay_json.stderr.decode("utf-8")
    assert "🎉" in replay_json_out
    assert json.loads(replay_json_out)["goal"] == goal


# ---------------------------------------------------------------------------
# BUG-5: API key / URL validation and header injection defense
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_key",
    ["sk-bad\nX-Injected: 1", "sk-bad\r\nX-Injected: 1", "sk-bad\n", "sk-\tbad", "sk-\x7fbad", "sk-" + chr(0x1F600)],
)
def test_bug5_invalid_api_keys_rejected_without_echoing_value(bad_key: str) -> None:
    with pytest.raises(ConfigError) as excinfo:
        resolve_api_key("openai", {"OPENAI_API_KEY": bad_key})
    message = str(excinfo.value)
    assert "invalid characters" in message and "OPENAI_API_KEY" in message
    assert "sk-bad" not in message and "\n" not in message


def test_bug5_api_key_whitespace_rules_preserve_normal_trimming() -> None:
    assert resolve_api_key("openai", {"OPENAI_API_KEY": "   ", "SAYCLICK_API_KEY": "\t"}) == (None, None)
    assert resolve_api_key("openai", {"OPENAI_API_KEY": " sk-a "}) == ("sk-a", "OPENAI_API_KEY")


def test_bug5_load_config_rejects_bad_key(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="invalid characters"):
        load_config(env={"SAYCLICK_BACKEND": "openai", "OPENAI_API_KEY": "sk-bad\nX: 1"}, cwd=str(tmp_path))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:abc/v1",
        "http://127.0.0.1:99999/v1",
        "http://127.0.0.1:0/v1",
        "http://127.0.0.1:1/a b",
        "http://exa mple.com/v1",
        "http://exa\tmple.com/v1",
        "http://127.0.0.1:1/v1\nX-Injected: 1",
        "http://[::1/v1",
    ],
)
def test_bug5_invalid_base_urls_rejected_at_config_time(url: str) -> None:
    with pytest.raises(ConfigError):
        _validate_url(url, "base_url")


def test_bug5_valid_urls_still_accepted() -> None:
    assert _validate_url("http://127.0.0.1:8080/v1/", "base_url") == "http://127.0.0.1:8080/v1"
    assert _validate_url("https://[::1]:8443/v1", "base_url") == "https://[::1]:8443/v1"
    assert _validate_url("https://api.openai.com/v1", "base_url") == "https://api.openai.com/v1"


def test_bug5_http_client_rejects_header_injection_without_echo_or_request(http_server) -> None:
    url = server_base(http_server) + "/v1/chat/completions"
    for headers in (
        {"Authorization": "Bearer sk-bad\nX-Injected: 1"},
        {"x-api-key": "sk-bad\r\nX-Injected: 1"},
        {"Authorization": "Bearer sk-é"},
    ):
        with pytest.raises(BackendError) as excinfo:
            HttpClient(timeout_s=2, max_retries=0, backoff_s=0).post_json(
                url, {"a": 1}, headers, backend_label="openai"
            )
        message = str(excinfo.value)
        assert "invalid HTTP header" in message
        assert "sk-bad" not in message and "sk-é" not in message
    assert http_server.requests == []


def test_bug5_openai_backend_with_direct_bad_key_never_echoes_it(http_server) -> None:
    from sayclick.backends import OpenAICompatBackend

    backend = OpenAICompatBackend(
        planner_model="p",
        fast_model="f",
        base_url=server_base(http_server),
        api_key="sk-direct\nX-Injected: 1",
        http=HttpClient(timeout_s=2, max_retries=0, backoff_s=0),
    )
    with pytest.raises(BackendError) as excinfo:
        backend.complete(ChatRequest(system="s", user="u", model="p"))
    assert "sk-direct" not in str(excinfo.value)
    assert http_server.requests == []


def test_bug5_cli_bad_key_is_clean_rc2_and_never_traced(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SAYCLICK_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-bad\nX-Injected: 1")
    monkeypatch.setenv("SAYCLICK_MAX_RETRIES", "0")
    trace = tmp_path / "bad-key.jsonl"
    rc = cli.main(["run", "do a thing", "--backend", "openai", "--dry-run", "--trace", str(trace)])
    captured = capsys.readouterr()
    assert rc == 2
    assert "Traceback" not in captured.err + captured.out
    assert "invalid characters" in captured.err
    assert "sk-bad" not in captured.err + captured.out
    assert not trace.exists()


# ---------------------------------------------------------------------------
# BUG-6: non-UTF-8 config file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [b"[agent]\nmax_steps = 5\n# \xff\xfe invalid\n", "[agent]\nmax_steps = 5\n".encode("utf-16")],
    ids=["invalid-utf8", "utf16-bom"],
)
def test_bug6_non_utf8_config_is_config_error(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "sayclick.toml"
    path.write_bytes(content)
    with pytest.raises(ConfigError, match="Could not read config file"):
        load_config(str(path), env={}, cwd=str(tmp_path))


def test_bug6_non_utf8_config_cli_is_clean(tmp_path: Path, capsys) -> None:
    bad = tmp_path / "bad-encoding.toml"
    bad.write_bytes("[agent]\nmax_steps = 5\n".encode("utf-16"))
    rc = cli.main(["--config", str(bad), "doctor"])
    captured = capsys.readouterr()
    assert rc == 2
    assert "Could not read config file" in captured.err
    assert "Traceback" not in captured.err + captured.out


# ---------------------------------------------------------------------------
# BUG-7: linear brace scanning
# ---------------------------------------------------------------------------


def test_bug7_brace_flood_is_linear_and_unclosed_braces_do_not_hide_objects() -> None:
    started = time.perf_counter()
    with pytest.raises(SchemaError):
        extract_json_object("{" * 30000)
    assert time.perf_counter() - started < 2.0

    started = time.perf_counter()
    prose = ("word " * 50_000) + "{" + ("more " * 50_000)
    with pytest.raises(SchemaError):
        extract_json_object(prose)
    assert time.perf_counter() - started < 2.0

    # A valid object nested under thousands of stray unclosed opens is still found
    # without recursive tree walking.
    assert extract_json_object("{" * 20000 + '{"ok": true}') == {"ok": True}
    assert extract_json_object('stray { prose then {"ok": true} still prose') == {"ok": True}
    assert extract_json_object('{"bad": } {"ok": true}') == {"ok": True}


# ---------------------------------------------------------------------------
# BUG-8: replay --json strict JSON (no NaN/Infinity)
# ---------------------------------------------------------------------------


def test_bug8_replay_rejects_non_finite_trace_values_and_never_emits_nan(tmp_path: Path, capsys) -> None:
    nan_plan = tmp_path / "nan-plan.jsonl"
    nan_plan.write_text(
        RUN_START + '\n{"type":"plan","goal":"g","summary":"s","success_criteria":[NaN],"steps":[]}\n',
        encoding="utf-8",
    )
    with pytest.raises(TraceError, match="non-finite"):
        replay_trace(nan_plan)
    rc = cli.main(["replay", str(nan_plan), "--json"])
    captured = capsys.readouterr()
    assert rc == 2
    assert "NaN" not in captured.out
    assert "Traceback" not in captured.err
    assert "sayclick: error:" in captured.err

    inf_plan = tmp_path / "inf-plan.jsonl"
    inf_plan.write_text(
        RUN_START + '\n{"type":"plan","goal":"g","summary":"s","success_criteria":[1e999],"steps":[]}\n',
        encoding="utf-8",
    )
    with pytest.raises(TraceError, match="non-finite"):
        replay_trace(inf_plan)


def test_bug8_strict_json_renderer_rejects_nan() -> None:
    with pytest.raises(SayClickError, match="strict JSON"):
        cli._render_json({"x": float("nan")}, what="test output")
    assert json.loads(cli._render_json({"x": 1.5, "emoji": "🎉"}, what="test output"))["emoji"] == "🎉"


# ---------------------------------------------------------------------------
# BUG-9: precise loopback detection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8000/v1",
        "http://127.1.2.3:9/v1",
        "http://localhost:11434",
        "http://LOCALHOST/v1",
        "http://box.localhost:1234",
        "http://[::1]:8080/v1",
        "http://0.0.0.0:11434",
    ],
)
def test_bug9_real_loopback_urls(url: str) -> None:
    assert is_loopback_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1.evil.example/v1",
        "http://127.evil.example/v1",
        "http://127.0.0.1@evil.example/v1",
        "http://localhost.evil.example/v1",
        "http://128.0.0.1/v1",
        "https://api.openai.com/v1",
        "not a url at all",
        "",
    ],
)
def test_bug9_non_loopback_urls(url: str) -> None:
    assert is_loopback_url(url) is False


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost.:11434/v1",
        "http://127.0.0.1./v1",
        "http://[::ffff:127.0.0.1]:8080/v1",
    ],
)
def test_bug9_loopback_accepts_trailing_dot_and_ipv4_mapped_ipv6(url: str) -> None:
    assert is_loopback_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost\t.evil/v1",
        "http://[::1/v1",
        "http://127.0.0.1\x00.evil/v1",
    ],
)
def test_bug9_loopback_rejects_control_chars_and_malformed_hosts(url: str) -> None:
    assert is_loopback_url(url) is False


def test_bug9_keyless_openai_not_allowed_for_127_prefix_hostname(tmp_path: Path) -> None:
    cfg = load_config(
        env={"SAYCLICK_BACKEND": "openai", "SAYCLICK_BASE_URL": "http://127.0.0.1.evil.example/v1"},
        cwd=str(tmp_path),
    )
    assert cfg.requires_api_key() is True
    with pytest.raises(BackendAuthError):
        create_backend(cfg)


# ---------------------------------------------------------------------------
# BUG-10: injected live executor cannot bypass mock/dry-run
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("config_dry_run", [True, False], ids=["dry-run-true", "dry-run-false"])
def test_bug10_injected_live_executor_is_forced_dry_under_mock(tmp_path: Path, config_dry_run: bool) -> None:
    driver = FakeDriver()
    executor = ActionExecutor(dry_run=False, driver=driver, settle_ms=0)
    agent = Agent(Config(dry_run=config_dry_run), MockBackend(), executor=executor)
    result = agent.run("demo", trace_path=tmp_path / "bypass.jsonl")
    assert result.dry_run is True
    assert result.status == "completed"
    assert driver.calls == []
    assert executor.dry_run is True
    assert agent._kill_switch is None
    trace = load_trace(result.trace_path)
    assert trace.dry_run is True
    assert [a.status for a in trace.actions] == ["dry_run", "dry_run", "dry_run"]


def test_bug10_injected_live_executor_is_forced_dry_under_config_dry_run(tmp_path: Path) -> None:
    driver = FakeDriver()
    executor = ActionExecutor(dry_run=False, driver=driver, settle_ms=0)
    backend = ScriptedBackend(
        [
            _plan_one_step(),
            json.dumps({"action": "move", "x": 0.5, "y": 0.5, "reason": "go", "step_complete": True}),
            json.dumps({"action": "done", "reason": "done"}),
        ],
        name="scripted",
    )
    config = Config(dry_run=True, trace_dir=str(tmp_path / "traces"))
    agent = Agent(config, backend, executor=executor, capture_fn=_synthetic_capture())
    result = agent.run("go")
    assert result.dry_run is True and result.status == "completed"
    assert driver.calls == []
    assert executor.dry_run is True


def test_bug10_unforceable_custom_executor_is_replaced_by_safe_dry_run(tmp_path: Path) -> None:
    class UnforceableExecutor:
        @property
        def dry_run(self) -> bool:
            return False

        def execute(self, *args, **kwargs):
            raise AssertionError("unsafe custom executor must not run under mock/dry-run")

    agent = Agent(Config(dry_run=True), MockBackend(), executor=UnforceableExecutor())  # type: ignore[arg-type]
    result = agent.run("demo", trace_path=tmp_path / "custom.jsonl")
    assert result.dry_run is True and result.status == "completed"
    assert all(a.status == "dry_run" for a in load_trace(result.trace_path).actions)
