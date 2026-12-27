"""Audio input detection (stdlib only) for doctor and voice workflows."""

from __future__ import annotations

import ctypes
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from .errors import AudioUnavailableError


@dataclass(frozen=True)
class AudioStatus:
    available: bool
    inputs: int
    detail: str
    decisive: bool = True


def _detect_windows() -> AudioStatus:
    try:
        winmm = ctypes.WinDLL("winmm")
        winmm.waveInGetNumDevs.restype = ctypes.c_uint
        count = int(winmm.waveInGetNumDevs())
    except Exception as exc:
        return AudioStatus(
            False, 0, f"Could not query Windows audio devices ({type(exc).__name__}: {exc})", decisive=False
        )
    if count > 0:
        return AudioStatus(True, count, f"{count} audio input device(s) detected via winmm")
    return AudioStatus(
        False,
        0,
        "no audio input device found (winmm waveInGetNumDevs returned 0)",
    )


def _count_alsa_cards(text: str) -> int:
    return sum(1 for line in text.splitlines() if re.match(r"^\s*\d+\s+\[", line, re.ASCII))


def _detect_linux() -> AudioStatus:
    cards = Path("/proc/asound/cards")
    if cards.is_file():
        try:
            text = cards.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        count = _count_alsa_cards(text)
        if count > 0:
            return AudioStatus(True, count, f"{count} ALSA sound card(s) detected")
    sound_dir = Path("/dev/snd")
    if sound_dir.is_dir():
        try:
            captures = sorted(sound_dir.glob("pcmC*D*c"))
        except OSError:
            captures = []
        if captures:
            return AudioStatus(True, len(captures), f"{len(captures)} ALSA capture device(s) detected")
    return AudioStatus(
        False,
        0,
        "no ALSA sound card or capture device found (/proc/asound/cards and /dev/snd)",
    )


def detect_audio() -> AudioStatus:
    """Best-effort, side-effect-free detection of an audio input device."""

    if sys.platform == "win32":
        return _detect_windows()
    if sys.platform.startswith("linux"):
        return _detect_linux()
    if sys.platform == "darwin":
        return AudioStatus(
            False,
            0,
            "stdlib audio probing is inconclusive on macOS; optional voice extras use PortAudio directly",
            decisive=False,
        )
    return AudioStatus(
        False, 0, f"audio probing is not implemented for platform {sys.platform!r}", decisive=False
    )


def require_audio_input() -> AudioStatus:
    """Raise a clean ``AudioUnavailableError`` when no microphone is usable."""

    status = detect_audio()
    if not status.available and status.decisive:
        raise AudioUnavailableError(
            f"No usable audio input device found ({status.detail}). "
            'Connect a microphone, or type your goal instead: sayclick run "..." --mock'
        )
    return status
