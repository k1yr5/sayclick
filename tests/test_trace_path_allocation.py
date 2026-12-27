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
