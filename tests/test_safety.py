"""Tests for the KillSwitch latch, pynput listener path and Windows polling path."""

from __future__ import annotations

import ctypes
import sys
from types import ModuleType, SimpleNamespace

import pytest

from sayclick import safety
from sayclick.safety import KillSwitch


def test_disabled_switch_never_starts_a_driver_and_only_latches_on_trigger() -> None:
    switch = KillSwitch("escape", enabled=False, prefer_pynput=False).start()

    assert switch.hotkey == "esc"
    assert switch.driver == "disabled"
    assert switch.poll() is False
    assert switch.triggered is False

    switch.trigger()
    assert switch.triggered is True
    assert switch.poll() is True

    switch.reset()
    assert switch.triggered is False
    assert switch.poll() is False


def test_win32_poll_reads_the_configured_virtual_key_and_latches_on_high_bit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_vks: list[int] = []
    state = {"value": 0x0001}

    def get_async_key_state(vk: int) -> int:
        seen_vks.append(vk)
        return state["value"]

    monkeypatch.setattr(safety.sys, "platform", "win32")
    monkeypatch.setattr(
        ctypes,
        "windll",
        SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=get_async_key_state)),
        raising=False,
    )

    switch = KillSwitch("escape", enabled=True, prefer_pynput=False)
    with switch as active:
        assert active is switch
        assert active.driver == "win32-poll"

        # Low bit set (key was pressed since the last query) must not stop the run.
        assert active.poll() is False
        assert seen_vks == [0x1B]

        # High bit set means the key is down right now.
        state["value"] = 0x8000
        assert active.poll() is True
        assert active.triggered is True

        # Latched: later polls stay true without asking Windows again.
        state["value"] = 0
        assert active.poll() is True
        assert seen_vks == [0x1B, 0x1B]


def test_win32_poll_failure_is_treated_as_not_pressed(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_key_state(vk: int) -> int:
        raise OSError("user32 unavailable")

    monkeypatch.setattr(safety.sys, "platform", "win32")
    monkeypatch.setattr(
        ctypes,
        "windll",
        SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=broken_key_state)),
        raising=False,
    )

    switch = KillSwitch("f4", enabled=True, prefer_pynput=False).start()

    assert switch.driver == "win32-poll"
    assert switch.poll() is False
    assert switch.triggered is False


def test_non_windows_without_pynput_falls_back_to_interrupt_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(safety.sys, "platform", "linux")
    switch = KillSwitch("f12", enabled=True, prefer_pynput=False).start()

    assert switch.driver == "interrupt-only"
    assert switch.poll() is False
    switch.trigger()
    assert switch.poll() is True


def test_pynput_listener_starts_on_matching_key_and_stops_on_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeKey:
        esc = "KEY_ESC"
        f1 = "KEY_F1"

    class _FakeListener:
        def __init__(self, on_press: object) -> None:
            self.on_press = on_press
            self.daemon = False
            self.started = False
            self.stopped = False

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True

    fake_keyboard = SimpleNamespace(Key=_FakeKey, Listener=_FakeListener)
    fake_pynput = ModuleType("pynput")
    fake_pynput.keyboard = fake_keyboard  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pynput", fake_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", fake_keyboard)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("f1", enabled=True)
    with switch:
        assert switch.driver == "pynput-listener"
        listener = switch._listener
        assert listener is not None
        assert listener.daemon is True
        assert listener.started is True

        listener.on_press("KEY_ESC")
        assert switch.triggered is False
        assert switch.poll() is False

        listener.on_press("KEY_F1")
        assert switch.triggered is True
        assert switch.poll() is True

    assert listener.stopped is True
    assert switch._listener is None
    # Stopping an already stopped switch is a no-op.
    switch.stop()


def test_pynput_start_failure_falls_back_to_win32_polling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _BrokenListener:
        def __init__(self, on_press: object) -> None:
            self.on_press = on_press

        def start(self) -> None:
            raise RuntimeError("listener startup failed")

    class _FakeKey:
        esc = "KEY_ESC"

    fake_keyboard = SimpleNamespace(Key=_FakeKey, Listener=_BrokenListener)
    fake_pynput = ModuleType("pynput")
    fake_pynput.keyboard = fake_keyboard  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pynput", fake_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", fake_keyboard)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(safety.sys, "platform", "win32")
    monkeypatch.setattr(
        ctypes,
        "windll",
        SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=lambda vk: 0)),
        raising=False,
    )

    switch = KillSwitch("esc", enabled=True).start()

    assert switch.driver == "win32-poll"
    assert switch._listener is None
    assert switch.poll() is False


def test_stop_swallows_listener_errors_and_clears_the_reference() -> None:
    class _BrokenStopListener:
        def stop(self) -> None:
            raise RuntimeError("already stopped")

    switch = KillSwitch("esc", enabled=True)
    switch._listener = _BrokenStopListener()

    switch.stop()

    assert switch._listener is None


def test_start_reuses_an_active_pynput_listener_instead_of_leaking_a_second(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeKey:
        esc = "KEY_ESC"

    class _FakeListener:
        instances: list["_FakeListener"] = []

        def __init__(self, on_press: object) -> None:
            self.on_press = on_press
            self.daemon = False
            self.started = False
            self.stopped = False
            _FakeListener.instances.append(self)

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True

    fake_keyboard = SimpleNamespace(Key=_FakeKey, Listener=_FakeListener)
    fake_pynput = ModuleType("pynput")
    fake_pynput.keyboard = fake_keyboard  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pynput", fake_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", fake_keyboard)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("esc", enabled=True)
    first = switch.start()
    second = switch.start()

    assert first is switch and second is switch
    assert switch.driver == "pynput-listener"
    assert len(_FakeListener.instances) == 1
    listener = _FakeListener.instances[0]
    assert listener.started is True
    assert switch._listener is listener

    switch.stop()
    assert listener.stopped is True
    assert switch._listener is None

    # After stopping, a fresh start is allowed and creates one new listener.
    switch.start()
    assert len(_FakeListener.instances) == 2
    assert _FakeListener.instances[1].started is True
    switch.stop()
    assert all(item.stopped for item in _FakeListener.instances)


def test_missing_pynput_key_target_never_starts_a_listener(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeKey:
        esc = "KEY_ESC"

    class _UnexpectedListener:
        def __init__(self, on_press: object) -> None:
            raise AssertionError("listener must not be created without a matching target key")

    fake_keyboard = SimpleNamespace(Key=_FakeKey, Listener=_UnexpectedListener)
    fake_pynput = ModuleType("pynput")
    fake_pynput.keyboard = fake_keyboard  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pynput", fake_pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", fake_keyboard)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(safety.sys, "platform", "linux")

    switch = KillSwitch("f1", enabled=True).start()

    assert switch.driver == "interrupt-only"
    assert switch._listener is None
    assert switch.poll() is False
