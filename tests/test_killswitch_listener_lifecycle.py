"""Listener lifecycle and key-matching edges for ``KillSwitch``."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from sayclick import safety
from sayclick.safety import KillSwitch


class _RecordingListener:
    instances: list["_RecordingListener"] = []

    def __init__(self, on_press: object) -> None:
        self.on_press = on_press
        self.started = 0
        self.stop_calls = 0
        self.daemon = False
        _RecordingListener.instances.append(self)

    def start(self) -> None:
        self.started += 1

    def stop(self) -> None:
        self.stop_calls += 1


def _install_fake_pynput(monkeypatch: pytest.MonkeyPatch) -> None:
    keyboard = SimpleNamespace(
        Key=SimpleNamespace(esc="KEY_ESC", f12="KEY_F12"),
        Listener=_RecordingListener,
    )
    fake_pynput = ModuleType("pynput")
    fake_pynput.keyboard = keyboard  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pynput", fake_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", keyboard)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(safety.sys, "platform", "linux")


def test_on_press_only_latches_for_the_configured_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _RecordingListener.instances.clear()
    _install_fake_pynput(monkeypatch)

    switch = KillSwitch("f12", enabled=True).start()
    listener = _RecordingListener.instances[-1]

    assert switch.driver == "pynput-listener"
    assert listener.started == 1
    assert listener.daemon is True

    # Another key (including the default Esc) must not trip a custom hotkey.
    listener.on_press("KEY_ESC")
    assert switch.triggered is False
    assert switch.poll() is False

    listener.on_press("KEY_F12")
    assert switch.triggered is True
    assert switch.poll() is True


def test_start_is_idempotent_while_a_listener_is_active(monkeypatch: pytest.MonkeyPatch) -> None:
    _RecordingListener.instances.clear()
    _install_fake_pynput(monkeypatch)

    switch = KillSwitch("esc", enabled=True).start()
    again = switch.start()

    assert again is switch
    assert len(_RecordingListener.instances) == 1
    assert _RecordingListener.instances[0].started == 1


def test_stop_then_start_spins_up_a_fresh_listener(monkeypatch: pytest.MonkeyPatch) -> None:
    _RecordingListener.instances.clear()
    _install_fake_pynput(monkeypatch)

    switch = KillSwitch("esc", enabled=True).start()
    first = _RecordingListener.instances[-1]
    switch.stop()
    assert first.stop_calls == 1

    switch.start()

    assert len(_RecordingListener.instances) == 2
    second = _RecordingListener.instances[-1]
    assert second is not first
    assert second.started == 1
    assert switch._listener is second
    assert switch.driver == "pynput-listener"
