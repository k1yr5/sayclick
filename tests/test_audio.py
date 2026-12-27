"""Stdlib audio-device detection and clean missing-device errors."""

from __future__ import annotations

from pathlib import Path

import pytest

from sayclick import audio as audio_module
from sayclick.audio import AudioStatus, detect_audio, require_audio_input
from sayclick.errors import AudioUnavailableError


def test_detect_audio_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio_module.sys, "platform", "win32")

    class FakeWinMM:
        def __init__(self, count: int):
            class FakeFunction:
                restype = None

                def __call__(self) -> int:
                    return count

            self.waveInGetNumDevs = FakeFunction()

    monkeypatch.setattr(audio_module.ctypes, "WinDLL", lambda name: FakeWinMM(2), raising=False)
    status = detect_audio()
    assert status == AudioStatus(True, 2, "2 audio input device(s) detected via winmm")

    monkeypatch.setattr(audio_module.ctypes, "WinDLL", lambda name: FakeWinMM(0), raising=False)
    none = detect_audio()
    assert none.available is False and none.inputs == 0 and none.decisive is True
    assert "waveInGetNumDevs returned 0" in none.detail

    def broken(name):
        raise OSError("winmm.dll missing")

    monkeypatch.setattr(audio_module.ctypes, "WinDLL", broken, raising=False)
    exc_status = detect_audio()
    assert exc_status.available is False
    assert exc_status.decisive is False
    assert "Could not query Windows audio devices" in exc_status.detail


def test_detect_audio_linux_alsa_cards(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(audio_module.sys, "platform", "linux")
    cards = tmp_path / "cards"
    cards.write_text(
        " 0 [PCH            ]: HDA-Intel - HDA Intel PCH\n"
        "                      HDA Intel PCH at 0x1234 irq 30\n"
        " 1 [USB            ]: USB-Audio - USB Microphone\n"
        "                      Generic USB Microphone at usb-0000:00:14.0-1\n",
        encoding="utf-8",
    )
    missing_dir = tmp_path / "no-snd"
    mapping = {"/proc/asound/cards": cards, "/dev/snd": missing_dir}
    real_path = Path
    monkeypatch.setattr(audio_module, "Path", lambda p: mapping.get(str(p), real_path(p)))
    status = detect_audio()
    assert status.available is True
    assert status.inputs == 2
    assert "2 ALSA sound card(s) detected" in status.detail


def test_detect_audio_linux_dev_snd_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(audio_module.sys, "platform", "linux")
    snd = tmp_path / "snd"
    snd.mkdir()
    (snd / "pcmC0D0c").write_text("", encoding="utf-8")
    (snd / "pcmC1D0p").write_text("", encoding="utf-8")  # playback only, not counted
    mapping = {"/proc/asound/cards": tmp_path / "missing-cards", "/dev/snd": snd}
    real_path = Path
    monkeypatch.setattr(audio_module, "Path", lambda p: mapping.get(str(p), real_path(p)))
    status = detect_audio()
    assert status.available is True
    assert status.inputs == 1
    assert "1 ALSA capture device(s) detected" in status.detail


def test_detect_audio_linux_no_devices(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(audio_module.sys, "platform", "linux")
    cards = tmp_path / "cards"
    cards.write_text("--- no soundcards ---\n", encoding="utf-8")
    mapping = {"/proc/asound/cards": cards, "/dev/snd": tmp_path / "no-snd"}
    real_path = Path
    monkeypatch.setattr(audio_module, "Path", lambda p: mapping.get(str(p), real_path(p)))
    status = detect_audio()
    assert status.available is False
    assert status.inputs == 0
    assert status.decisive is True
    assert "no ALSA sound card or capture device found" in status.detail


def test_detect_audio_linux_unreadable_cards_falls_through(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(audio_module.sys, "platform", "linux")

    class UnreadableCards:
        def is_file(self) -> bool:
            return True

        def read_text(self, encoding: str = "utf-8", errors: str = "replace") -> str:
            raise PermissionError("permission denied")

    mapping = {"/proc/asound/cards": UnreadableCards(), "/dev/snd": tmp_path / "no-snd"}
    real_path = Path
    monkeypatch.setattr(audio_module, "Path", lambda p: mapping.get(str(p), real_path(p)))
    status = detect_audio()
    assert status.available is False
    assert status.inputs == 0
    assert status.decisive is True
    assert "no ALSA sound card or capture device found" in status.detail


def test_detect_audio_linux_unreadable_snd_dir_falls_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(audio_module.sys, "platform", "linux")

    class UnreadableSnd:
        def is_dir(self) -> bool:
            return True

        def glob(self, pattern: str):
            raise PermissionError("permission denied")

    mapping = {"/proc/asound/cards": tmp_path / "missing-cards", "/dev/snd": UnreadableSnd()}
    real_path = Path
    monkeypatch.setattr(audio_module, "Path", lambda p: mapping.get(str(p), real_path(p)))
    status = detect_audio()
    assert status.available is False
    assert status.inputs == 0
    assert status.decisive is True
    assert "no ALSA sound card or capture device found" in status.detail


def test_detect_audio_macos_and_other_platforms_are_inconclusive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio_module.sys, "platform", "darwin")
    mac = detect_audio()
    assert mac.available is False and mac.decisive is False
    assert "inconclusive on macOS" in mac.detail

    monkeypatch.setattr(audio_module.sys, "platform", "plan9")
    other = detect_audio()
    assert other.available is False and other.decisive is False
    assert "not implemented" in other.detail


def test_detect_audio_real_environment_returns_well_formed_status() -> None:
    status = detect_audio()
    assert isinstance(status, AudioStatus)
    assert isinstance(status.available, bool)
    assert isinstance(status.inputs, int) and status.inputs >= 0
    assert isinstance(status.detail, str) and status.detail
    assert isinstance(status.decisive, bool)


def test_require_audio_input_raises_with_actionable_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio_module, "detect_audio", lambda: AudioStatus(False, 0, "no mic detected"))
    with pytest.raises(AudioUnavailableError) as excinfo:
        require_audio_input()
    message = str(excinfo.value)
    assert "No usable audio input device found (no mic detected)" in message
    assert "sayclick run" in message
    assert "--mock" in message


def test_require_audio_input_allows_available_or_inconclusive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio_module, "detect_audio", lambda: AudioStatus(True, 1, "one mic"))
    assert require_audio_input().available is True

    monkeypatch.setattr(
        audio_module, "detect_audio", lambda: AudioStatus(False, 0, "inconclusive", decisive=False)
    )
    assert require_audio_input().detail == "inconclusive"


def test_count_alsa_cards_accepts_tabs_and_ignores_non_card_lines() -> None:
    text = (
        "--- no soundcards ---\n"
        "\t0 [PCH\t]: HDA-Intel - HDA Intel PCH\n"
        "1 [USB]: USB-Audio - USB Microphone\n"
        "  2 cards without bracket\n"
        "card 3 [foo]\n"
        "  [4] missing number\n"
    )
    assert audio_module._count_alsa_cards(text) == 2

def test_count_alsa_cards_handles_multi_digit_and_zero_padded_card_indexes() -> None:
    # Real /proc/asound/cards lines keep a fixed-width "%2i [" index field, so a
    # machine with ten or more cards legitimately emits two-digit indexes.
    text = (
        " 0 [PCH            ]: HDA-Intel - HDA Intel PCH\n"
        " 1 [USB            ]: USB-Audio - USB Microphone\n"
        "10 [NVidia         ]: HDA-Intel - HDA NVidia\n"
        "99 [Loopback       ]: Loopback - Loopback\n"
    )
    assert audio_module._count_alsa_cards(text) == 4


def test_count_alsa_cards_ignores_non_ascii_digits_and_whitespace() -> None:
    # /proc/asound/cards is plain ASCII. Without re.ASCII, \d also matches
    # Arabic-Indic or fullwidth digits and \s matches U+3000, so a device name
    # that happened to start that way would be counted as an extra card.
    text = (
        " 0 [PCH            ]: HDA-Intel - HDA Intel PCH\n"
        "\u0663 [USB           ]: USB-Audio - fake Arabic-Indic index\n"
        "\uff11 [NVidia        ]: HDA-Intel - fake fullwidth index\n"
        "\u3000 2\u3000[Loopback       ]: Loopback - fake ideographic space\n"
        "\u00a03 [HDMI           ]: HDA-Intel - fake no-break space\n"
    )
    assert audio_module._count_alsa_cards(text) == 1
