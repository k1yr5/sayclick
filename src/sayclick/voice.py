"""Optional voice input: record a short clip and transcribe it locally.

Requires the ``voice`` extra: ``sounddevice`` (capture) and
``faster-whisper`` (local speech-to-text). Nothing is uploaded to a cloud
speech service; only the transcribed goal reaches the configured model.
"""

from __future__ import annotations

import importlib.util
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .audio import require_audio_input
from .errors import AudioUnavailableError, MissingDependencyError, VoiceError

VOICE_INSTALL_HINT = 'pip install "sayclick[voice]"'


def _find_spec(name: str) -> Any:
    return importlib.util.find_spec(name)


@dataclass(frozen=True)
class VoiceDependencies:
    sounddevice: bool
    faster_whisper: bool

    @property
    def ready(self) -> bool:
        return self.sounddevice and self.faster_whisper

    @property
    def missing(self) -> tuple[str, ...]:
        missing: list[str] = []
        if not self.sounddevice:
            missing.append("sounddevice")
        if not self.faster_whisper:
            missing.append("faster-whisper")
        return tuple(missing)


def voice_deps_status() -> VoiceDependencies:
    return VoiceDependencies(
        sounddevice=_find_spec("sounddevice") is not None,
        faster_whisper=_find_spec("faster_whisper") is not None,
    )


def ensure_voice_deps() -> None:
    deps = voice_deps_status()
    if not deps.ready:
        raise MissingDependencyError(
            f"Voice input needs optional dependencies ({', '.join(deps.missing)}). "
            f"Install them with: {VOICE_INSTALL_HINT}. "
            'You can always type a goal instead: sayclick run "..." --mock'
        )


def _normalize_transcript(result: Any) -> str:
    if result is None:
        return ""
    if isinstance(result, str):
        return " ".join(result.split())
    if isinstance(result, (bytes, bytearray, Mapping)):
        # Iterating these would treat byte values or dict keys as transcript text.
        raise VoiceError(
            f"Transcriber returned an unsupported result type: {type(result).__name__}"
        )
    parts: list[str] = []
    try:
        iterator = iter(result)
    except TypeError as exc:
        raise VoiceError(
            f"Transcriber returned an unsupported result type: {type(result).__name__}"
        ) from exc
    for segment in iterator:
        if isinstance(segment, str):
            text = segment
        elif hasattr(segment, "text") and isinstance(segment.text, str):
            text = segment.text
        elif isinstance(segment, dict) and isinstance(segment.get("text"), str):
            text = segment["text"]
        else:
            raise VoiceError(
                f"Transcriber returned an unsupported segment type: {type(segment).__name__}"
            )
        parts.append(text)
    return " ".join(" ".join(parts).split())


def _default_recorder(seconds: float, samplerate: int, device: Optional[Any]) -> Any:
    try:
        import sounddevice as sd  # type: ignore[import-not-found]
    except Exception as exc:
        raise MissingDependencyError(
            f"sounddevice is not available ({exc}). Install voice extras with: {VOICE_INSTALL_HINT}"
        ) from exc
    try:
        frames = sd.rec(
            int(round(seconds * samplerate)),
            samplerate=samplerate,
            channels=1,
            dtype="float32",
            device=device,
        )
        sd.wait()
    except Exception as exc:
        raise AudioUnavailableError(
            f"Audio capture failed: {type(exc).__name__}: {exc}. "
            "Check your microphone and input device, or type your goal instead."
        ) from exc
    try:
        return frames.reshape(-1)
    except Exception:
        return frames


def _default_transcriber(audio: Any, samplerate: int, whisper_model: str) -> Any:
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except Exception as exc:
        raise MissingDependencyError(
            f"faster-whisper is not available ({exc}). Install voice extras with: {VOICE_INSTALL_HINT}"
        ) from exc
    try:
        model = WhisperModel(whisper_model, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(audio, beam_size=1, vad_filter=True)
        return list(segments)
    except Exception as exc:
        raise VoiceError(f"Speech-to-text failed: {type(exc).__name__}: {exc}") from exc


def listen(
    seconds: float = 5.0,
    whisper_model: str = "base",
    *,
    samplerate: int = 16000,
    device: Optional[Any] = None,
    recorder: Optional[Callable[[int, float], Any]] = None,
    transcriber: Optional[Callable[[Any, int, str], Any]] = None,
    check_device: bool = True,
) -> str:
    """Record ``seconds`` of audio and return the transcribed goal text."""

    if (
        isinstance(seconds, bool)
        or not isinstance(seconds, (int, float))
        or not math.isfinite(float(seconds))
        or not 0.5 <= float(seconds) <= 60.0
    ):
        raise VoiceError("Recording duration must be between 0.5 and 60 seconds.")
    if isinstance(samplerate, bool) or not isinstance(samplerate, int) or samplerate <= 0:
        raise VoiceError("samplerate must be a positive integer.")
    if not isinstance(whisper_model, str) or not whisper_model.strip():
        raise VoiceError("whisper model name must not be empty.")

    if recorder is None and transcriber is None:
        ensure_voice_deps()
    if check_device and recorder is None:
        require_audio_input()

    if recorder is None:
        record_fn: Callable[[int, float], Any] = lambda sr, secs: _default_recorder(secs, sr, device)
    else:
        record_fn = recorder
    try:
        audio = record_fn(samplerate, float(seconds))
    except (MissingDependencyError, AudioUnavailableError, VoiceError):
        raise
    except Exception as exc:
        raise AudioUnavailableError(
            f"Audio capture failed: {type(exc).__name__}: {exc}. "
            "Check your microphone, or type your goal instead."
        ) from exc

    if transcriber is None:
        transcribe_fn: Callable[[Any, int, str], Any] = _default_transcriber
    else:
        transcribe_fn = transcriber
    try:
        raw_segments = transcribe_fn(audio, samplerate, whisper_model.strip())
    except (MissingDependencyError, AudioUnavailableError, VoiceError):
        raise
    except Exception as exc:
        raise VoiceError(f"Speech-to-text failed: {type(exc).__name__}: {exc}") from exc

    text = _normalize_transcript(raw_segments)
    if not text:
        raise VoiceError(
            "No speech was detected in the recording. Try again, speak clearly, or type your goal."
        )
    return text
