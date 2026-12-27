"""Optional voice pipeline: dependency checks, recorder/transcriber injection, errors."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from sayclick import voice as voice_module
from sayclick.errors import AudioUnavailableError, MissingDependencyError, VoiceError
from sayclick.voice import VoiceDependencies, ensure_voice_deps, listen, voice_deps_status


def test_voice_deps_status_and_ensure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice_module, "_find_spec", lambda name: None)
    deps = voice_deps_status()
    assert deps == VoiceDependencies(sounddevice=False, faster_whisper=False)
    assert deps.ready is False
    assert deps.missing == ("sounddevice", "faster-whisper")
    with pytest.raises(MissingDependencyError) as excinfo:
        ensure_voice_deps()
    message = str(excinfo.value)
    assert "sounddevice, faster-whisper" in message
    assert 'pip install "sayclick[voice]"' in message
    assert "sayclick run" in message

    monkeypatch.setattr(
        voice_module, "_find_spec", lambda name: object() if name == "sounddevice" else None
    )
    partly = voice_deps_status()
    assert partly.ready is False and partly.missing == ("faster-whisper",)
    with pytest.raises(MissingDependencyError, match="faster-whisper"):
        ensure_voice_deps()

    monkeypatch.setattr(
        voice_module,
        "_find_spec",
        lambda name: object() if name in ("sounddevice", "faster_whisper") else None,
    )
    ready = voice_deps_status()
    assert ready.ready is True and ready.missing == ()
    ensure_voice_deps()  # no raise


def test_listen_with_injected_recorder_and_transcriber() -> None:
    calls: dict[str, object] = {}

    def recorder(samplerate: int, seconds: float):
        calls["record"] = (samplerate, seconds)
        return [0.1, 0.2, 0.3]

    def transcriber(audio, samplerate: int, model: str):
        calls["transcribe"] = (audio, samplerate, model)
        return [SimpleNamespace(text="  open "), SimpleNamespace(text=" settings  ")]

    text = listen(seconds=3, whisper_model="tiny", recorder=recorder, transcriber=transcriber)
    assert text == "open settings"
    assert calls["record"] == (16000, 3.0)
    assert calls["transcribe"] == ([0.1, 0.2, 0.3], 16000, "tiny")


def test_listen_accepts_generators_strings_and_dict_segments() -> None:
    def recorder(sr, secs):
        return [0.0]

    generator = listen(
        recorder=recorder,
        transcriber=lambda audio, sr, name: ({"text": "segment"} for _ in range(2)),
    )
    assert generator == "segment segment"

    plain = listen(recorder=recorder, transcriber=lambda audio, sr, name: "  hello   world ")
    assert plain == "hello world"

    mixed = listen(
        recorder=recorder,
        transcriber=lambda audio, sr, name: [{"text": "alpha"}, "beta"],
    )
    assert mixed == "alpha beta"


@pytest.mark.parametrize("empty_result", [[], None, "", "   ", [SimpleNamespace(text="  ")], iter([])])
def test_listen_no_speech_is_clean_error(empty_result) -> None:
    with pytest.raises(VoiceError, match="No speech was detected"):
        listen(
            recorder=lambda sr, secs: [0.0],
            transcriber=lambda audio, sr, name: empty_result,
        )


def test_listen_rejects_unknown_segment_type() -> None:
    with pytest.raises(VoiceError, match="unsupported segment type"):
        listen(
            recorder=lambda sr, secs: [0.0],
            transcriber=lambda audio, sr, name: [123],
        )
    with pytest.raises(VoiceError, match="unsupported result type"):
        listen(recorder=lambda sr, secs: [0.0], transcriber=lambda audio, sr, name: 123)


@pytest.mark.parametrize("bad_result", [b"hello", bytearray(b"hi"), {"text": "hello"}])
def test_listen_rejects_bytes_and_bare_mapping_results(bad_result: object) -> None:
    with pytest.raises(VoiceError, match="unsupported result type"):
        listen(
            recorder=lambda sr, secs: [0.0],
            transcriber=lambda audio, sr, name: bad_result,
        )


def test_listen_wraps_recorder_and_transcriber_errors() -> None:
    def bad_recorder(sr, secs):
        raise RuntimeError("mic unplugged")

    with pytest.raises(AudioUnavailableError, match="Audio capture failed: RuntimeError: mic unplugged"):
        listen(recorder=bad_recorder, transcriber=lambda a, s, n: "text")

    def missing_recorder(sr, secs):
        raise MissingDependencyError("no sounddevice")

    with pytest.raises(MissingDependencyError, match="no sounddevice"):
        listen(recorder=missing_recorder, transcriber=lambda a, s, n: "text")

    with pytest.raises(VoiceError, match="Speech-to-text failed: RuntimeError: boom"):
        listen(recorder=lambda sr, secs: [0.0], transcriber=lambda a, s, n: (_ for _ in ()).throw(RuntimeError("boom")))

    with pytest.raises(MissingDependencyError, match="no whisper"):
        listen(
            recorder=lambda sr, secs: [0.0],
            transcriber=lambda a, s, n: (_ for _ in ()).throw(MissingDependencyError("no whisper")),
        )


@pytest.mark.parametrize("seconds", [0, 0.49, 60.01, -1, True, float("nan"), float("inf"), "5"])
def test_listen_validates_duration_before_any_side_effect(seconds) -> None:
    called: list[bool] = []

    def recorder(sr, secs):
        called.append(True)
        return [0.0]

    with pytest.raises(VoiceError, match="Recording duration must be between 0.5 and 60 seconds"):
        listen(seconds=seconds, recorder=recorder, transcriber=lambda a, s, n: "text")  # type: ignore[arg-type]
    assert called == []


@pytest.mark.parametrize("seconds", [0.5, 5, 60, 60.0])
def test_listen_accepts_inclusive_duration_boundaries(seconds) -> None:
    seen: list[tuple[int, float]] = []

    def recorder(sr, secs):
        seen.append((sr, secs))
        return [0.0]

    result = listen(
        seconds=seconds,
        recorder=recorder,
        transcriber=lambda a, s, n: "open notes",
    )
    assert result == "open notes"
    assert seen == [(16000, float(seconds))]

def test_listen_validates_samplerate_and_model_name() -> None:
    recorder = lambda sr, secs: [0.0]
    with pytest.raises(VoiceError, match="samplerate must be a positive integer"):
        listen(samplerate=0, recorder=recorder, transcriber=lambda a, s, n: "x")
    with pytest.raises(VoiceError, match="samplerate must be a positive integer"):
        listen(samplerate=True, recorder=recorder, transcriber=lambda a, s, n: "x")  # type: ignore[arg-type]
    with pytest.raises(VoiceError, match="whisper model name must not be empty"):
        listen(whisper_model="  ", recorder=recorder, transcriber=lambda a, s, n: "x")


def test_listen_checks_dependencies_before_device(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice_module, "_find_spec", lambda name: None)
    with pytest.raises(MissingDependencyError, match="optional dependencies"):
        listen()


def test_listen_probes_audio_device_when_using_default_recorder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        voice_module,
        "require_audio_input",
        lambda: (_ for _ in ()).throw(AudioUnavailableError("No usable audio input device found")),
    )
    with pytest.raises(AudioUnavailableError, match="No usable audio input device"):
        listen(transcriber=lambda audio, sr, name: "unused")


def test_listen_can_skip_probe_and_uses_default_recorder(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[tuple[float, int, object]] = []

    def fake_default_recorder(seconds: float, samplerate: int, device):
        recorded.append((seconds, samplerate, device))
        return [0.5, 0.5]

    monkeypatch.setattr(voice_module, "_default_recorder", fake_default_recorder)
    monkeypatch.setattr(
        voice_module, "require_audio_input", lambda: (_ for _ in ()).throw(AssertionError("should not probe"))
    )
    text = listen(
        seconds=2,
        samplerate=8000,
        device="usb-mic",
        transcriber=lambda audio, sr, name: "turn on the lights",
        check_device=False,
    )
    assert text == "turn on the lights"
    assert recorded == [(2.0, 8000, "usb-mic")]


def test_default_recorder_and_transcriber_error_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    # _default_recorder wraps sounddevice.rec errors cleanly when the module is importable.
    class FakeSoundDevice:
        @staticmethod
        def rec(*args, **kwargs):
            raise RuntimeError("PortAudio error: no default input device")

    monkeypatch.setitem(__import__("sys").modules, "sounddevice", FakeSoundDevice)
    with pytest.raises(AudioUnavailableError, match="Audio capture failed: RuntimeError: PortAudio error"):
        voice_module._default_recorder(1.0, 16000, None)

    class FakeSoundDeviceOk:
        @staticmethod
        def rec(*args, **kwargs):
            class Frames:
                def reshape(self, n):
                    return [0.1, 0.2]

            return Frames()

        @staticmethod
        def wait():
            return None

    monkeypatch.setitem(__import__("sys").modules, "sounddevice", FakeSoundDeviceOk)
    assert voice_module._default_recorder(1.0, 16000, None) == [0.1, 0.2]

    # _default_transcriber with a fake faster_whisper module.
    class FakeWhisperModel:
        def __init__(self, name, device=None, compute_type=None):
            self.name = name
            self.device = device
            self.compute_type = compute_type

        def transcribe(self, audio, beam_size=1, vad_filter=True):
            assert beam_size == 1 and vad_filter is True
            return iter(["segment-one", "segment-two"]), {"language": "en"}

    fake_module = SimpleNamespace(WhisperModel=FakeWhisperModel)
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper", fake_module)
    segments = voice_module._default_transcriber([0.1], 16000, "base")
    assert segments == ["segment-one", "segment-two"]

    class BrokenWhisperModel:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("model download failed")

    monkeypatch.setitem(
        __import__("sys").modules, "faster_whisper", SimpleNamespace(WhisperModel=BrokenWhisperModel)
    )
    with pytest.raises(VoiceError, match="Speech-to-text failed: RuntimeError: model download failed"):
        voice_module._default_transcriber([0.1], 16000, "base")


def test_default_voice_backends_missing_or_without_reshape(monkeypatch: pytest.MonkeyPatch) -> None:
    # A sounddevice module that cannot be imported is reported as a missing dependency.
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    with pytest.raises(MissingDependencyError, match="sounddevice is not available"):
        voice_module._default_recorder(1.0, 16000, None)

    # Recorded frames without a reshape() method are returned untouched.
    class OpaqueFrames:
        waited = False

    frames = OpaqueFrames()

    class FakeSoundDevice:
        @staticmethod
        def rec(*args, **kwargs):
            return frames

        @staticmethod
        def wait():
            frames.waited = True

    monkeypatch.setitem(sys.modules, "sounddevice", FakeSoundDevice)
    assert voice_module._default_recorder(0.5, 8000, None) is frames
    assert frames.waited is True

    # A faster_whisper module that cannot be imported is reported the same way.
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with pytest.raises(MissingDependencyError, match="faster-whisper is not available"):
        voice_module._default_transcriber([0.1], 16000, "base")


def test_listen_uses_default_transcriber_when_transcriber_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def fake_transcriber(audio, samplerate, whisper_model):
        seen.update(audio=audio, samplerate=samplerate, whisper_model=whisper_model)
        return "open the notes app"

    monkeypatch.setattr(voice_module, "_default_transcriber", fake_transcriber)
    audio = [0.25, 0.5]
    text = listen(
        seconds=1.5,
        whisper_model="tiny",
        samplerate=16000,
        recorder=lambda sr, secs: audio,
        transcriber=None,
        check_device=False,
    )
    assert text == "open the notes app"
    assert seen == {"audio": audio, "samplerate": 16000, "whisper_model": "tiny"}
