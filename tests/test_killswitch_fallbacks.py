"""Fallback and cleanup edges for ``KillSwitch.start`` / ``stop``."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from sayclick import safety
from sayclick.safety import KillSwitch


def _install_fake_pynput(monkeypatch: pytest.MonkeyPatch, keyboard: object) -> None:
    fake_pynput = ModuleType("pynput")
    fake_pynput.keyboard = keyboard  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pynput", fake_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", keyboard)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())


def test_pynput_without_matching_key_attribute_falls_back_to_interrupt_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The installed pynput version has no attribute for the configured key.
    keyboard = SimpleNamespace(Key=SimpleNamespace(esc="KEY_ESC"), Listener=object)
    _install_fake_pynput(monkeypatch, keyboard)
    monkeypatch.setattr(safety.sys, "platform", "linux")

    switch = KillSwitch("f12", enabled=True).start()

    assert switch.driver == "interrupt-only"
    assert switch._listener is None
    assert switch.poll() is False


def test_pynput_without_matching_key_attribute_still_uses_win32_poll_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    keyboard = SimpleNamespace(Key=SimpleNamespace(esc="KEY_ESC"), Listener=object)
    _install_fake_pynput(monkeypatch, keyboard)
    monkeypatch.setattr(safety.sys, "platform", "win32")

    switch = KillSwitch("f12", enabled=True).start()

    assert switch.driver == "win32-poll"
    assert switch._listener is None
    assert switch.poll() is False


def test_listener_start_failure_falls_back_and_leaves_no_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _ExplodingListener:
        def __init__(self, on_press: object) -> None:
            self.on_press = on_press

        def start(self) -> None:
            raise OSError("display unavailable")

    keyboard = SimpleNamespace(Key=SimpleNamespace(esc="KEY_ESC"), Listener=_ExplodingListener)
    _install_fake_pynput(monkeypatch, keyboard)
    monkeypatch.setattr(safety.sys, "platform", "win32")

    switch = KillSwitch("escape", enabled=True).start()

    assert switch.driver == "win32-poll"
    assert switch._listener is None
    assert switch.triggered is False


def test_stop_swallows_listener_errors_and_clears_the_reference() -> None:
    class _StubbornListener:
        def __init__(self) -> None:
            self.stop_calls = 0

        def stop(self) -> None:
            self.stop_calls += 1
            raise RuntimeError("listener already dead")

    switch = KillSwitch(enabled=False)
    stubborn = _StubbornListener()
    switch._listener = stubborn

    switch.stop()

    assert stubborn.stop_calls == 1
    assert switch._listener is None
    # A second stop has nothing left to clean up.
    switch.stop()
    assert stubborn.stop_calls == 1
