"""JSONL trace writing, loading, validation, and deterministic replay."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from sayclick.agent import Agent
from sayclick.backends.mock import MockBackend
from sayclick.config import Config
from sayclick.errors import TraceError
from sayclick.trace import (
    TraceWriter,
    default_trace_path,
    load_trace,
    read_trace_events,
    replay_trace,
)


def write_jsonl(path: Path, events: list[dict | str]) -> Path:
    lines = []
    for event in events:
        lines.append(event if isinstance(event, str) else json.dumps(event))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_mock_trace(tmp_path: Path, **config_kwargs):
    events: list[dict] = []
    config = Config(trace_dir=str(tmp_path / "traces"), **config_kwargs)
    agent = Agent(config, MockBackend(), on_event=events.append)
    result = agent.run("Open the demo folder and verify the result")
    return result, events


# ---------------------------------------------------------------------------
# TraceWriter
# ---------------------------------------------------------------------------


def test_trace_writer_creates_parents_and_writes_jsonl(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "deeper" / "trace.jsonl"
    with TraceWriter(path) as writer:
        first = writer.write("run_start", goal="hello", dry_run=True)
        second = writer.write({"type": "finish", "status": "completed"})
    assert first["type"] == "run_start" and first["ts"].endswith("Z")
    assert second["ts"].endswith("Z")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    decoded = [json.loads(line) for line in lines]
    assert decoded[0]["goal"] == "hello" and decoded[0]["dry_run"] is True
    assert decoded[1]["type"] == "finish"
    assert list(decoded[0])[0] == "type"
    assert decoded[0]["ts"].endswith("Z")


def test_trace_writer_custom_clock_and_explicit_ts(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    writer = TraceWriter(path, clock=lambda: "FIXED-TS")
    try:
        ev = writer.write("plan", summary="s")
        assert ev["ts"] == "FIXED-TS"
        ev2 = writer.write({"type": "finish", "status": "completed", "ts": "KEEP-ME"})
        assert ev2["ts"] == "KEEP-ME"
    finally:
        writer.close()
    writer.close()  # idempotent
    with pytest.raises(TraceError, match="closed"):
        writer.write("late")


def test_trace_writer_rejects_bad_events_without_breaking(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    writer = TraceWriter(path)
    try:
        with pytest.raises(TraceError, match="non-empty 'type'"):
            writer.write({"goal": "x"})
        with pytest.raises(TraceError, match="non-empty 'type'"):
            writer.write("")
        with pytest.raises(TraceError, match="type string or a mapping"):
            writer.write(123)  # type: ignore[arg-type]
        with pytest.raises(TraceError, match="Could not serialize"):
            writer.write("x", bad={1, 2})
        with pytest.raises(TraceError, match="Could not serialize"):
            writer.write("x", bad=float("nan"))
        ok = writer.write("finish", status="completed", note="unicode: caf\u00e9")
        assert ok["note"] == "unicode: caf\u00e9"
    finally:
        writer.close()
    text = path.read_text(encoding="utf-8")
    assert "caf\u00e9" in text  # ensure_ascii=False


def test_trace_writer_open_failure(tmp_path: Path) -> None:
    directory = tmp_path / "is-a-dir"
    directory.mkdir()
    with pytest.raises(TraceError, match="Could not open trace file"):
        TraceWriter(directory)

def test_trace_writer_write_failure_reports_the_trace_path(tmp_path: Path) -> None:
    writer = TraceWriter(tmp_path / "trace.jsonl")

    class BrokenHandle:
        def write(self, _text: str) -> int:
            raise OSError("disk full")

        def flush(self) -> None:
            return None

        def close(self) -> None:
            return None

    real_handle = writer._fh
    writer._fh = BrokenHandle()  # type: ignore[assignment]
    try:
        with pytest.raises(TraceError, match=r"Could not write trace file .*trace\.jsonl: disk full"):
            writer.write("plan", ok=True)
    finally:
        writer._fh = real_handle
        writer.close()


def test_default_trace_path_is_unique_and_uses_timestamp(tmp_path: Path) -> None:
    trace_dir = tmp_path / "new-traces"
    moment = datetime(2026, 12, 25, 12, 30, 45, tzinfo=timezone.utc)
    first = default_trace_path(trace_dir, now=moment)
    assert trace_dir.is_dir()
    assert first.parent == trace_dir
    assert first.name.startswith("run-20261225-123045-")
    assert first.suffix == ".jsonl"
    assert len(first.name) == len("run-20261225-123045-") + 6 + len(".jsonl")
    first.write_text("{}", encoding="utf-8")
    second = default_trace_path(trace_dir, now=moment)
    assert second != first
    assert second.name.startswith("run-20261225-123045-")


def test_default_trace_path_failure_when_dir_is_file(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(TraceError, match="Could not create trace directory"):
        default_trace_path(blocker)


# ---------------------------------------------------------------------------
# Mock trace and replay end-to-end
# ---------------------------------------------------------------------------


def test_mock_trace_structure_and_replay(tmp_path: Path) -> None:
    result, emitted = run_mock_trace(tmp_path)
    trace_path = result.trace_path
    assert trace_path.is_file()
    assert trace_path.parent == tmp_path / "traces"

    pairs = read_trace_events(trace_path)
    event_types = [event["type"] for _, event in pairs]
    assert event_types == [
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
    assert [event for _, event in pairs] == emitted

    trace = load_trace(trace_path)
    assert trace.goal == "Open the demo folder and verify the result"
    assert trace.backend == "mock"
    assert trace.dry_run is True
    assert trace.status == "completed"
    assert trace.run_start["mode"] == "mock"
    assert trace.run_start["version"] == 1
    assert trace.plan is not None and len(trace.plan["steps"]) == 3
    assert trace.finish is not None
    assert trace.finish["actions_executed"] == 3
    assert trace.finish["steps_completed"] == 3
    assert trace.finish["trace"] == str(trace_path)

    assert len(trace.actions) == 3
    assert [recorded.action.kind for recorded in trace.actions] == ["move", "click", "scroll"]
    assert [recorded.status for recorded in trace.actions] == ["dry_run", "dry_run", "dry_run"]
    assert [recorded.step_index for recorded in trace.actions] == [0, 1, 2]
    assert [recorded.pixels for recorded in trace.actions] == [(403, 194), (403, 194), (527, 334)]
    assert [(r.frame_width, r.frame_height) for r in trace.actions] == [(960, 540)] * 3
    assert all(r.detail.startswith("would ") for r in trace.actions)
    assert all(r.finalizing is False for r in trace.actions)

    replay = replay_trace(trace_path)
    assert replay.trace is not None
    assert replay.replayed_count == 3
    assert replay.skipped_count == 0
    assert len(replay.steps) == 3
    assert [step.step_label for step in replay.steps] == ["step 1", "step 2", "step 3"]
    assert [step.pixels for step in replay.steps] == [(403, 194), (403, 194), (527, 334)]
    assert replay.steps[0].would == "would move pointer to (0.42, 0.36) -> pixel (403, 194)"
    assert replay.steps[1].would == "would click left at (0.42, 0.36) -> pixel (403, 194)"
    assert replay.steps[2].would == "would scroll down 3 at (0.55, 0.62) -> pixel (527, 334)"
    assert all(step.skipped_reason is None for step in replay.steps)
    as_dict = replay.to_dict()
    json.dumps(as_dict)
    assert as_dict["replayed_count"] == 3
    assert as_dict["steps"][0]["step"] == "step 1"
    assert as_dict["steps"][0]["pixels"] == [403, 194]


# ---------------------------------------------------------------------------
# Hand-crafted traces: fallbacks, skipped actions, incomplete traces
# ---------------------------------------------------------------------------


def test_replay_skips_killed_and_unknown_actions_and_uses_run_start_frame(tmp_path: Path) -> None:
    path = write_jsonl(
        tmp_path / "mixed.jsonl",
        [
            "",
            {"type": "run_start", "version": 1, "goal": "Mixed", "backend": "openai", "dry_run": False, "frame": {"width": 100, "height": 50}},
            {"type": "unknown_event", "foo": "bar"},
            {"type": "action", "step_index": 0, "status": "executed", "action": {"action": "move", "x": 0.5, "y": 0.5}},
            {"type": "action", "step_index": 1, "status": "dry_run", "frame": {"width": 100, "height": 50}, "action": {"action": "click", "x": 0.5, "y": 0.5}},
            {"type": "action", "step_index": 2, "status": "killed", "action": {"action": "wait", "seconds": 2}},
            {"type": "action", "step_index": None, "finalizing": True, "status": "weird", "action": {"action": "key", "key": "enter"}},
            "",
        ],
    )
    trace = load_trace(path)
    assert trace.status == "incomplete"
    assert trace.dry_run is False
    assert len(trace.actions) == 4
    assert [a.status for a in trace.actions] == ["executed", "dry_run", "killed", "weird"]
    assert [a.pixels for a in trace.actions] == [(50, 25), (50, 25), None, None]
    assert trace.actions[3].finalizing is True
    assert trace.actions[3].step_index is None

    replay = replay_trace(path)
    assert replay.replayed_count == 2
    assert replay.skipped_count == 2
    assert replay.steps[0].would == "would move pointer to (0.5, 0.5) -> pixel (50, 25)"
    assert replay.steps[1].would == "would click left at (0.5, 0.5) -> pixel (50, 25)"
    assert replay.steps[2].would is None and "killed" in (replay.steps[2].skipped_reason or "")
    assert replay.steps[3].would is None and "weird" in (replay.steps[3].skipped_reason or "")
    assert replay.steps[3].step_label == "final check"
    assert replay.to_dict()["steps"][2]["skipped_reason"]


def test_trace_with_bom_and_blank_lines_is_read(tmp_path: Path) -> None:
    path = tmp_path / "bom.jsonl"
    content = (
        json.dumps({"type": "run_start", "goal": "g", "backend": "mock"})
        + "\n\n"
        + json.dumps({"type": "finish", "status": "completed"})
        + "\n"
    )
    path.write_text(content, encoding="utf-8-sig")
    pairs = read_trace_events(path)
    assert [event["type"] for _, event in pairs] == ["run_start", "finish"]
    assert [line for line, _ in pairs] == [1, 3]
    trace = load_trace(path)
    assert trace.status == "completed"
    assert trace.actions == ()


def test_trace_round_trips_unicode_line_separators(tmp_path: Path) -> None:
    # U+2028/U+2029/U+0085 are valid unescaped inside JSON strings and
    # TraceWriter writes them raw; reading must only split on real newlines.
    path = tmp_path / "unicode.jsonl"
    text = "first line\u2028second line\u2029next\u0085nel"
    with TraceWriter(path) as writer:
        writer.write("run_start", goal="notes", backend="mock", dry_run=True)
        writer.write(
            "action",
            step_index=0,
            status="dry_run",
            frame={"width": 100, "height": 50},
            action={"action": "type", "text": text, "reason": "typing"},
        )
        writer.write("finish", status="completed")
    pairs = read_trace_events(path)
    assert [event["type"] for _, event in pairs] == ["run_start", "action", "finish"]
    trace = load_trace(path)
    assert len(trace.actions) == 1
    assert trace.actions[0].action.text == text
    replay = replay_trace(path)
    assert replay.replayed_count == 1
    assert replay.steps[0].recorded.action.text == text
    dumped = json.dumps(replay.to_dict(), allow_nan=False)
    assert json.loads(dumped)["steps"][0]["action"]["text"] == text


def test_finalizing_action_step_label(tmp_path: Path) -> None:
    path = write_jsonl(
        tmp_path / "final.jsonl",
        [
            {"type": "run_start", "goal": "g", "frame": {"width": 10, "height": 10}},
            {"type": "action", "step_index": None, "finalizing": True, "status": "executed", "action": {"action": "move", "x": 1, "y": 0}},
        ],
    )
    replay = replay_trace(path)
    assert replay.steps[0].step_label == "final check"
    assert replay.steps[0].pixels == (9, 0)


# ---------------------------------------------------------------------------
# Trace errors
# ---------------------------------------------------------------------------


def test_trace_errors_missing_and_bad_files(tmp_path: Path) -> None:
    with pytest.raises(TraceError, match="Trace file not found"):
        load_trace(tmp_path / "missing.jsonl")
    directory = tmp_path / "dir"
    directory.mkdir()
    with pytest.raises(TraceError, match="not a file"):
        load_trace(directory)

    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n  \n", encoding="utf-8")
    with pytest.raises(TraceError, match="trace is empty"):
        load_trace(empty)

    bad_utf8 = tmp_path / "bad-utf8.jsonl"
    bad_utf8.write_bytes(b"\xff\xfe\x00\x00")
    with pytest.raises(TraceError, match="Could not read trace file"):
        load_trace(bad_utf8)


@pytest.mark.parametrize(
    ("lines", "match"),
    [
        ([json.dumps({"type": "plan"})], "first event must be 'run_start'"),
        ([json.dumps({"type": "run_start"}), "{not json"], r":2: invalid JSON"),
        ([json.dumps({"type": "run_start"}), "[1, 2]"], r":2: expected a JSON object"),
        ([json.dumps({"type": "run_start"}), json.dumps({"foo": 1})], r":2: .*non-empty 'type'"),
        (
            [json.dumps({"type": "run_start", "frame": {"width": 0, "height": 10}})],
            "frame.width must be a positive integer",
        ),
        (
            [json.dumps({"type": "run_start", "frame": {"width": 10, "height": True}})],
            "frame.height must be a positive integer",
        ),
        (
            [
                json.dumps({"type": "run_start"}),
                json.dumps({"type": "action", "status": "executed", "action": {"action": "move", "x": 0.5, "y": 0.5}}),
            ],
            "has no frame dimensions",
        ),
        (
            [
                json.dumps({"type": "run_start", "frame": {"width": 10, "height": 10}}),
                json.dumps({"type": "action", "status": "executed"}),
            ],
            r":2: action event is missing an 'action' object",
        ),
        (
            [
                json.dumps({"type": "run_start", "frame": {"width": 10, "height": 10}}),
                json.dumps({"type": "action", "status": "executed", "action": {"action": "move", "x": 2.0, "y": 0.5}}),
            ],
            r":2: invalid recorded action: .*outside normalized bounds",
        ),
        (
            [
                json.dumps({"type": "run_start", "frame": {"width": 10, "height": 10}}),
                json.dumps({"type": "action", "status": "executed", "action": {"action": "done"}}),
            ],
            r":2: invalid recorded action: action must be one of",
        ),
        (
            [
                json.dumps({"type": "run_start", "frame": {"width": 10, "height": 10}}),
                json.dumps({"type": "action", "status": "executed", "step_index": "first", "action": {"action": "wait", "seconds": 1}}),
            ],
            "step_index must be an integer or null",
        ),
        (
            [
                json.dumps({"type": "run_start", "frame": {"width": 10, "height": 10}}),
                json.dumps({"type": "action", "status": "executed", "frame": {"width": -5, "height": 10}, "action": {"action": "wait", "seconds": 1}}),
            ],
            "frame.width must be a positive integer",
        ),
        (
            [
                json.dumps({"type": "run_start", "frame": {"width": 10, "height": 10}}),
                json.dumps({"type": "action", "status": "executed", "frame": "big", "action": {"action": "wait", "seconds": 1}}),
            ],
            "frame must be an object",
        ),
    ],
)
def test_load_trace_validation_errors(tmp_path: Path, lines: list[str], match: str) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(TraceError, match=match):
        load_trace(path)


def test_load_trace_rejects_excessively_nested_json_lines(tmp_path: Path) -> None:
    path = tmp_path / "deep.jsonl"
    path.write_text(
        json.dumps({"type": "run_start"}) + "\n" + "[" * 600 + "]" * 600 + "\n",
        encoding="utf-8",
    )
    with pytest.raises(TraceError, match=r":2: invalid JSON: nesting is too deep"):
        load_trace(path)


def test_load_trace_depth_scan_ignores_brackets_inside_strings(tmp_path: Path) -> None:
    # One line with far more than 512 bracket characters, but nearly all of
    # them sit inside string values (including escaped quotes and escaped
    # backslashes), so the nesting guard must not count them.
    noise = '{"key": "value with } and [ and { and \\" quote"}' * 200
    assert noise.count("{") + noise.count("[") > 512
    path = write_jsonl(
        tmp_path / "string-noise.jsonl",
        [
            {"type": "run_start", "goal": noise, "frame": {"width": 5, "height": 5}},
            {"type": "finish", "status": "completed"},
        ],
    )
    trace = load_trace(path)
    assert trace.goal == noise
    assert trace.status == "completed"


def test_load_trace_depth_scan_still_catches_deep_nesting_after_string_noise(tmp_path: Path) -> None:
    # Escaped quotes and braces in an earlier string value must not throw off
    # the depth counter before the real 300-level object shows up.
    noise = '{"}"\\' * 220
    line = '{"goal": ' + json.dumps(noise) + ', "deep": ' + '{"k": ' * 300 + "1" + "}" * 300 + "}"
    assert line.count("{") + line.count("[") > 512
    path = tmp_path / "deep-after-noise.jsonl"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(TraceError, match=r":1: invalid JSON: nesting is too deep"):
        load_trace(path)


def test_replay_reports_line_numbers_for_later_errors(tmp_path: Path) -> None:
    path = write_jsonl(
        tmp_path / "later.jsonl",
        [
            {"type": "run_start", "goal": "g", "frame": {"width": 20, "height": 20}},
            {"type": "action", "status": "dry_run", "action": {"action": "move", "x": 0.1, "y": 0.1}},
            {"type": "action", "status": "dry_run", "action": {"action": "scroll", "x": 0.5, "y": 0.5, "direction": "up", "amount": 0}},
        ],
    )
    with pytest.raises(TraceError) as excinfo:
        load_trace(path)
    assert ":3:" in str(excinfo.value)
    assert "scroll.amount" in str(excinfo.value)


def test_unknown_status_defaults_and_missing_detail(tmp_path: Path) -> None:
    path = write_jsonl(
        tmp_path / "minimal.jsonl",
        [
            {"type": "run_start", "frame": {"width": 5, "height": 5}},
            {"type": "action", "action": {"action": "wait", "seconds": 1}},
        ],
    )
    trace = load_trace(path)
    assert trace.actions[0].status == "unknown"
    assert trace.actions[0].detail == ""
    replay = replay_trace(path)
    assert replay.replayed_count == 0 and replay.skipped_count == 1
    assert replay.steps[0].recorded.status == "unknown"


def test_committed_example_trace_replays() -> None:
    root = Path(__file__).resolve().parents[1]
    example = root / "examples" / "mock-trace.jsonl"
    assert example.is_file()
    trace = load_trace(example)
    assert trace.goal == "Open the demo folder and verify the three files"
    assert trace.backend == "mock"
    assert trace.dry_run is True
    assert trace.status == "completed"
    assert [a.action.kind for a in trace.actions] == ["move", "click", "scroll"]
    assert [a.pixels for a in trace.actions] == [(403, 194), (403, 194), (527, 334)]
    replay = replay_trace(example)
    assert replay.replayed_count == 3
    assert replay.skipped_count == 0
    assert replay.steps[2].would == "would scroll down 3 at (0.55, 0.62) -> pixel (527, 334)"
    assert replay.trace.finish is not None and replay.trace.finish["status"] == "completed"
