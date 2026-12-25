"""Doctor checks: pass/warn/fail logic, model config, screen, audio, drivers."""

from __future__ import annotations

import pytest

from sayclick import doctor as doctor_module
from sayclick.audio import AudioStatus
from sayclick.config import Config
from sayclick.doctor import Check, run_doctor
from sayclick.errors import ScreenUnavailableError
from sayclick.screen import ScreenFrame, make_synthetic_frame
from sayclick.voice import VoiceDependencies


@pytest.fixture(autouse=True)
def fake_capture(monkeypatch: pytest.MonkeyPatch):
    frame = make_synthetic_frame(64, 36)
    monkeypatch.setattr(doctor_module, "capture_screen", lambda *a, **k: frame)
    return frame


def by_name(checks: list[Check]) -> dict[str, Check]:
    return {check.name: check for check in checks}


def test_run_doctor_mock_default_has_no_failures() -> None:
    checks = run_doctor(Config())
    assert [c.name for c in checks] == [
        "python",
        "config",
        "model config",
        "screen",
        "audio",
        "input driver",
        "voice extras",
    ]
    result = by_name(checks)
    assert [c.status for c in checks if c.failed] == []
    assert result["python"].status == "pass"
    assert "Python" in result["python"].detail
    assert result["config"].status == "pass"
    assert "built-in defaults + environment" in result["config"].detail
    assert result["model config"].status == "pass"
    assert "backend=mock" in result["model config"].detail
    assert "offline deterministic simulator" in result["model config"].detail
    assert "planner=mock-planner" in result["model config"].detail
    assert "fast=mock-fast" in result["model config"].detail
    assert result["screen"].status == "pass"
    assert "1920x1080" not in result["screen"].detail  # fake frame is 64x36
    assert "via synthetic" in result["screen"].detail
    assert result["audio"].status in ("pass", "warn")
    assert result["input driver"].status == "pass"
    assert "dry-run/mock default needs no live input" in result["input driver"].detail
    assert result["voice extras"].status in ("pass", "warn")


def test_run_doctor_with_config_path_and_custom_models() -> None:
    cfg = Config(config_path="examples/sayclick.toml", planner_model="p1", fast_model="f1")
    checks = by_name(run_doctor(cfg))
    assert "examples/sayclick.toml" in checks["config"].detail
    assert "planner=p1" in checks["model config"].detail
    assert "fast=f1" in checks["model config"].detail


def test_model_config_openai_missing_key_fails() -> None:
    checks = by_name(run_doctor(Config(backend="openai")))
    check = checks["model config"]
    assert check.status == "fail"
    assert "Missing API key for backend 'openai'" in check.detail
    assert "OPENAI_API_KEY" in check.detail and "SAYCLICK_API_KEY" in check.detail


def test_model_config_openai_with_key_passes_without_leaking_key() -> None:
    cfg = Config(backend="openai", api_key="sk-very-secret", api_key_source="OPENAI_API_KEY")
    check = by_name(run_doctor(cfg))["model config"]
    assert check.status == "pass"
    assert "backend=openai" in check.detail
    assert "planner=gpt-4.1-mini" in check.detail
    assert "fast=gpt-4.1-nano" in check.detail
    assert "base_url=https://api.openai.com/v1" in check.detail
    assert "API key present via OPENAI_API_KEY" in check.detail
    assert "sk-very-secret" not in check.detail

    no_source = Config(backend="openai", api_key="sk-another")
    detail = by_name(run_doctor(no_source))["model config"].detail
    assert "API key present via configured key" in detail


def test_model_config_loopback_openai_and_ollama_need_no_key() -> None:
    local = Config(backend="openai", base_url="http://127.0.0.1:8080/v1")
    check = by_name(run_doctor(local))["model config"]
    assert check.status == "pass"
    assert "no API key needed for loopback endpoint" in check.detail

    ollama = by_name(run_doctor(Config(backend="ollama")))["model config"]
    assert ollama.status == "pass"
    assert "no API key needed for local Ollama (optional)" in ollama.detail
    assert "planner=qwen2.5vl:7b" in ollama.detail
    assert "fast=qwen2.5vl:3b" in ollama.detail
    assert "base_url=http://127.0.0.1:11434" in ollama.detail


def test_model_config_anthropic_missing_and_present_key() -> None:
    missing = by_name(run_doctor(Config(backend="anthropic")))["model config"]
    assert missing.status == "fail"
    assert "ANTHROPIC_API_KEY" in missing.detail
    present = by_name(
        run_doctor(Config(backend="anthropic", api_key="ak", api_key_source="ANTHROPIC_API_KEY"))
    )["model config"]
    assert present.status == "pass"
    assert "API key present via ANTHROPIC_API_KEY" in present.detail


def test_model_config_invalid_backend_fails() -> None:
    check = by_name(run_doctor(Config(backend="gemini")))["model config"]
    assert check.status == "fail"
    assert "unsupported backend" in check.detail


def test_screen_check_pass_warn_and_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = ScreenFrame(
        width=320,
        height=180,
        image_bytes=b"png-bytes",
        media_type="image/png",
        source="pillow",
        original_width=1920,
        original_height=1080,
    )
    monkeypatch.setattr(doctor_module, "capture_screen", lambda *a, **k: frame)
    check = doctor_module._check_screen(Config())
    assert check.status == "pass"
    assert "1920x1080 -> 320x180 image/png via pillow" in check.detail

    def unavailable(*a, **k):
        raise ScreenUnavailableError("no display server found")

    monkeypatch.setattr(doctor_module, "capture_screen", unavailable)
    # Mock/dry-run: warning only.
    mock_check = doctor_module._check_screen(Config(backend="mock"))
    assert mock_check.status == "warn"
    assert "mock/dry-run still work" in mock_check.detail
    dry_real = doctor_module._check_screen(Config(backend="openai", api_key="k", dry_run=True))
    assert dry_real.status == "warn"

    # Live real backend: screen failure is a hard failure.
    live = Config(backend="openai", base_url="http://127.0.0.1:9999/v1", api_key="k", dry_run=False)
    assert live.requires_api_key() is False
    live_check = doctor_module._check_screen(live)
    assert live_check.status == "fail"
    assert "screen capture unavailable for live mode" in live_check.detail

    def unexpected(*a, **k):
        raise ValueError("weird capture bug")

    monkeypatch.setattr(doctor_module, "capture_screen", unexpected)
    assert doctor_module._check_screen(Config()).status == "warn"
    assert "screen capture error" in doctor_module._check_screen(Config()).detail
    assert doctor_module._check_screen(live).status == "fail"


def test_audio_check_levels(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor_module, "detect_audio", lambda: AudioStatus(True, 2, "2 microphones detected"))
    passed = doctor_module._check_audio()
    assert passed.status == "pass" and "2 microphones detected" in passed.detail

    monkeypatch.setattr(doctor_module, "detect_audio", lambda: AudioStatus(False, 0, "no microphone found"))
    warned = doctor_module._check_audio()
    assert warned.status == "warn"
    assert "no audio input device" in warned.detail
    assert "optional" in warned.detail

    monkeypatch.setattr(
        doctor_module, "detect_audio", lambda: AudioStatus(False, 0, "inconclusive on macOS", decisive=False)
    )
    soft = doctor_module._check_audio()
    assert soft.status == "warn"
    assert "inconclusive on macOS; voice input is optional" in soft.detail


def test_input_driver_check(monkeypatch: pytest.MonkeyPatch) -> None:
    live = Config(backend="openai", base_url="http://127.0.0.1:9999/v1", api_key="k", dry_run=False)
    monkeypatch.setattr(doctor_module, "available_live_drivers", lambda: [])
    dry = doctor_module._check_input_driver(Config())
    assert dry.status == "pass"
    assert "available live drivers: none" in dry.detail
    failed = doctor_module._check_input_driver(live)
    assert failed.status == "fail"
    assert "no live input driver available" in failed.detail
    assert "sayclick[desktop]" in failed.detail

    monkeypatch.setattr(
        doctor_module, "available_live_drivers", lambda: ["pyautogui", "windows-sendinput"]
    )
    ok = doctor_module._check_input_driver(live)
    assert ok.status == "pass"
    assert "pyautogui, windows-sendinput" in ok.detail


def test_voice_extras_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        doctor_module, "voice_deps_status", lambda: VoiceDependencies(sounddevice=False, faster_whisper=False)
    )
    missing = doctor_module._check_voice_extras()
    assert missing.status == "warn"
    assert "sounddevice, faster-whisper" in missing.detail
    assert 'pip install "sayclick[voice]"' in missing.detail

    monkeypatch.setattr(
        doctor_module, "voice_deps_status", lambda: VoiceDependencies(sounddevice=True, faster_whisper=False)
    )
    partial = doctor_module._check_voice_extras()
    assert partial.status == "warn" and "faster-whisper" in partial.detail

    monkeypatch.setattr(
        doctor_module, "voice_deps_status", lambda: VoiceDependencies(sounddevice=True, faster_whisper=True)
    )
    ready = doctor_module._check_voice_extras()
    assert ready.status == "pass"


def test_check_live_detection_helpers() -> None:
    fake = Config(backend="mock", dry_run=False)
    assert doctor_module._needs_live(fake) is False
    dry_real = Config(backend="openai", api_key="k", base_url="http://127.0.0.1:1/v1", dry_run=True)
    assert doctor_module._needs_live(dry_real) is False
    live_real = Config(backend="openai", api_key="k", base_url="http://127.0.0.1:1/v1", dry_run=False)
    assert doctor_module._needs_live(live_real) is True


def test_check_clip_truncates() -> None:
    assert doctor_module._clip("a" * 500, 20) == "a" * 17 + "..."
    assert doctor_module._clip("  a   b  ", 20) == "a b"
