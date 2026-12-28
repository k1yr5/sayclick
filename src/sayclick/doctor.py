"""Environment diagnostics for ``sayclick doctor``."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from .audio import detect_audio
from .backends import create_backend
from .config import Config, is_loopback_url, validate_backend
from .errors import SayClickError, ScreenUnavailableError
from .executor import available_live_drivers
from .screen import capture_screen
from .voice import voice_deps_status


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # "pass" | "warn" | "fail"
    detail: str

    @property
    def failed(self) -> bool:
        return self.status == "fail"


def _clip(text: str, limit: int = 420) -> str:
    cleaned = " ".join(text.split())
    if limit <= 0:
        return ""
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 3:
        return cleaned[:limit]
    return cleaned[: limit - 3] + "..."


def _check_python() -> Check:
    version = sys.version_info
    rendered = f"{version.major}.{version.minor}.{version.micro}"
    if (version.major, version.minor) < (3, 10):
        return Check("python", "fail", f"Python {rendered} is too old; sayclick needs Python 3.10+")
    return Check("python", "pass", f"Python {rendered} (>= 3.10)")


def _check_config(config: Config) -> Check:
    if config.config_path:
        return Check("config", "pass", f"loaded {config.config_path} (env overrides applied)")
    return Check("config", "pass", "built-in defaults + environment (no sayclick.toml found)")


def _check_model_config(config: Config) -> Check:
    try:
        backend_name = validate_backend(config.backend)
        backend = create_backend(config)
    except SayClickError as exc:
        return Check("model config", "fail", str(exc))

    if backend_name == "mock":
        key_status = "no API key or network needed"
        base = "offline deterministic simulator"
    else:
        base = config.base_url_for(backend_name)
        if config.api_key:
            source = config.api_key_source or "configured key"
            key_status = f"API key present via {source}"
        elif config.requires_api_key(backend_name):
            return Check(
                "model config",
                "fail",
                f"missing API key for backend {backend_name!r}",
            )
        elif backend_name == "openai" and is_loopback_url(base):
            key_status = "no API key needed for loopback endpoint"
        elif backend_name == "ollama":
            key_status = "no API key needed for local Ollama (optional)"
        else:
            key_status = "no API key configured (optional)"
    detail = (
        f"backend={backend_name} | planner={backend.planner_model} | fast={backend.fast_model} | "
        f"base_url={base} | {key_status}"
    )
    return Check("model config", "pass", detail)


def _needs_live(config: Config) -> bool:
    return config.backend != "mock" and not config.dry_run


def _check_screen(config: Config) -> Check:
    live = _needs_live(config)
    try:
        frame = capture_screen(max_width=320, jpeg_quality=50)
    except ScreenUnavailableError as exc:
        detail = _clip(str(exc))
        if live:
            return Check("screen", "fail", f"screen capture unavailable for live mode: {detail}")
        return Check("screen", "warn", f"screen capture unavailable ({detail}); mock/dry-run still work")
    except Exception as exc:  # defensive: never let doctor crash
        detail = _clip(f"{type(exc).__name__}: {exc}")
        if live:
            return Check("screen", "fail", f"screen capture error for live mode: {detail}")
        return Check("screen", "warn", f"screen capture error ({detail}); mock/dry-run still work")
    return Check(
        "screen",
        "pass",
        f"{frame.original_width}x{frame.original_height} -> {frame.width}x{frame.height} "
        f"{frame.media_type} via {frame.source}",
    )


def _check_audio() -> Check:
    status = detect_audio()
    detail = _clip(status.detail)
    if status.available:
        return Check("audio", "pass", detail)
    if not status.decisive:
        return Check("audio", "warn", f"{detail}; voice input is optional")
    return Check(
        "audio",
        "warn",
        f"no audio input device ({detail}); voice input is optional -- type goals or use --mock",
    )


def _check_input_driver(config: Config) -> Check:
    drivers = available_live_drivers()
    available = ", ".join(drivers) if drivers else "none"
    if _needs_live(config):
        if drivers:
            return Check("input driver", "pass", f"live mode ready; driver preference: {available}")
        return Check(
            "input driver",
            "fail",
            "no live input driver available; install 'sayclick[desktop]' (pyautogui/pynput) "
            "or set dry_run = true",
        )
    return Check(
        "input driver",
        "pass",
        f"dry-run/mock default needs no live input; available live drivers: {available}",
    )


def _check_voice_extras() -> Check:
    deps = voice_deps_status()
    if deps.ready:
        return Check("voice extras", "pass", "sounddevice + faster-whisper are installed")
    missing = ", ".join(deps.missing)
    return Check(
        "voice extras",
        "warn",
        f"optional voice extras missing ({missing}); install with: pip install \"sayclick[voice]\"",
    )


def run_doctor(config: Config) -> list[Check]:
    """Run all environment checks. Never raises for environment failures."""

    return [
        _check_python(),
        _check_config(config),
        _check_model_config(config),
        _check_screen(config),
        _check_audio(),
        _check_input_driver(config),
        _check_voice_extras(),
    ]
