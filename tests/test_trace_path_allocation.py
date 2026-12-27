"""Allocation edge cases for ``default_trace_path`` filename collisions."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import sayclick.trace as trace_mod
from sayclick.errors import TraceError
from sayclick.trace import default_trace_path


def test_default_trace_path_skips_taken_token_and_returns_next_free_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    moment = datetime(2026, 12, 27, 9, 15, 0, tzinfo=timezone.utc)
    taken = tmp_path / "run-20261227-091500-aaaaaa.jsonl"
    taken.write_text("existing", encoding="utf-8")
    tokens = iter(["aaaaaa", "bbbbbb"])
    calls: list[int] = []

    def fake_token_hex(nbytes: int) -> str:
        calls.append(nbytes)
        return next(tokens)

    monkeypatch.setattr(trace_mod, "secrets", SimpleNamespace(token_hex=fake_token_hex))

    chosen = default_trace_path(tmp_path, now=moment)

    assert chosen == tmp_path / "run-20261227-091500-bbbbbb.jsonl"
    assert not chosen.exists()
    assert calls == [3, 3]
    # The colliding file must be left exactly as it was, never overwritten.
    assert taken.read_text(encoding="utf-8") == "existing"


def test_default_trace_path_gives_up_after_eight_collisions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    moment = datetime(2026, 12, 27, 9, 15, 0, tzinfo=timezone.utc)
    taken = tmp_path / "run-20261227-091500-ffffff.jsonl"
    taken.write_text("keep me", encoding="utf-8")
    attempts: list[int] = []

    def always_taken(nbytes: int) -> str:
        attempts.append(nbytes)
        return "ffffff"

    monkeypatch.setattr(trace_mod, "secrets", SimpleNamespace(token_hex=always_taken))

    with pytest.raises(TraceError, match="Could not allocate a unique trace file"):
        default_trace_path(tmp_path, now=moment)

    assert len(attempts) == 8
    assert taken.read_text(encoding="utf-8") == "keep me"
    assert [p.name for p in tmp_path.iterdir()] == [taken.name]


def test_default_trace_path_creates_missing_nested_directory_and_accepts_str(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    moment = datetime(2026, 12, 27, 9, 15, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(trace_mod, "secrets", SimpleNamespace(token_hex=lambda nbytes: "abc123"))
    target = tmp_path / "nested" / "deeper" / "traces"

    chosen = default_trace_path(str(target), now=moment)

    assert target.is_dir()
    assert chosen == target / "run-20261227-091500-abc123.jsonl"
    assert not chosen.exists()


def test_default_trace_path_reports_unusable_trace_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    blocker = tmp_path / "not-a-dir.txt"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(trace_mod, "secrets", SimpleNamespace(token_hex=lambda nbytes: "abc123"))

    # A regular file where the trace directory should be cannot be turned into
    # a directory; the OSError must surface as a clean TraceError instead of a
    # traceback, wherever the platform reports it.
    with pytest.raises(TraceError, match="Could not create trace directory") as exc_info:
        default_trace_path(blocker / "traces")
    assert str(blocker / "traces") in str(exc_info.value)
