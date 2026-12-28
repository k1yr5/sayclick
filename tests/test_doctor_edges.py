"""Edge cases for doctor checks: interpreter floor and late key detection."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sayclick import doctor as doctor_module
from sayclick.config import Config
from sayclick.doctor import Check, _check_model_config, _check_python, _clip
from sayclick.screen import make_synthetic_frame

@pytest.mark.parametrize(
    ("limit", "expected"),
    [(-5, ""), (0, ""), (1, "a"), (2, "al"), (3, "alp"), (4, "a...")],
)
def test_clip_honors_small_and_non_positive_limits(limit: int, expected: str) -> None:
    clipped = _clip("  alpha   beta  ", limit)
    assert clipped == expected
    assert len(clipped) <= max(limit, 0)

@pytest.fixture(autouse=True)
def fake_capture(monkeypatch: pytest.MonkeyPatch):
    frame = make_synthetic_frame(64, 36)
    monkeypatch.setattr(doctor_module, "capture_screen", lambda *a, **k: frame)
    return frame

def test_check_python_fails_below_the_3_10_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        doctor_module.sys, "version_info", SimpleNamespace(major=3, minor=9, micro=18)
    )
    check = _check_python()
    assert check == Check(
        "python", "fail", "Python 3.9.18 is too old; sayclick needs Python 3.10+"
    )
    assert check.failed is True

def test_check_python_passes_on_exact_minimum_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        doctor_module.sys, "version_info", SimpleNamespace(major=3, minor=10, micro=0)
    )
    check = _check_python()
    assert check == Check("python", "pass", "Python 3.10.0 (>= 3.10)")
    assert check.failed is False

def test_model_config_reports_missing_key_even_when_backend_object_was_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Defense in depth: if create_backend ever returns a backend for a
    # provider that requires a key while config.api_key is empty, doctor must
    # still flag the missing credential instead of printing a pass line.
    built = SimpleNamespace(planner_model="claude-planner", fast_model="claude-fast")
    monkeypatch.setattr(doctor_module, "create_backend", lambda cfg: built)
    check = _check_model_config(Config(backend="anthropic"))
    assert check.status == "fail"
    assert check.detail == "missing API key for backend 'anthropic'"
