"""Human-readable replay output for skipped actions and incomplete traces."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sayclick import cli

@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path

def write_jsonl(path: Path, events: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8")
    return path

def test_replay_text_prints_skip_lines_and_reports_missing_finish(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_jsonl(
        workdir / "partial.jsonl",
        [
            {
                "type": "run_start",
                "version": 1,
                "goal": "Partial run",
                "backend": "mock",
                "dry_run": True,
                "frame": {"width": 100, "height": 50},
            },
            {
                "type": "action",
                "step_index": 0,
                "status": "dry_run",
                "action": {"action": "click", "x": 0.5, "y": 0.5},
            },
            {
                "type": "action",
                "step_index": 1,
                "status": "killed",
                "action": {"action": "wait", "seconds": 2},
            },
        ],
    )

    code = cli.main(["replay", "partial.jsonl"])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    out = captured.out
    assert "[step 1] DRY-RUN: would click left at (0.5, 0.5) -> pixel (50, 25)" in out
    assert "[step 2] SKIP: wait (" in out
    assert "Recorded finish: none (trace may be incomplete)" in out
    assert "Replay OK - 1 action(s) validated as dry-run, 1 skipped. Nothing was executed." in out

    json_code = cli.main(["replay", "partial.jsonl", "--json"])
    json_out = capsys.readouterr().out
    assert json_code == 0
    payload = json.loads(json_out)
    assert payload["replayed_count"] == 1
    assert payload["skipped_count"] == 1
    assert payload["steps"][1]["would"] is None
    assert payload["steps"][1]["skipped_reason"]
