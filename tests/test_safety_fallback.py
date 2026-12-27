"""Edge cases for KillSwitch startup and polling fallbacks."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from sayclick import safety
from sayclick.safety import KillSwitch


def test_kill_switch_falls_back_when_pynput_listener_start_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenListener:
        def __init__(self, on_press):
            self.on_press = on_press
            self.daemon = False

        def start(self) -> None:
            raise OSError("listener unavailable")

    fake_key = SimpleNamespace(esc=object())
    fake_module = SimpleNamespace(
        keyboard=SimpleNamespace(Key=fake_key, Listener=lambda *, on_press: BrokenListener(on_press))
    )
    monkeypatch.setitem(sys.modules, "pynput", fake_module)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("esc", enabled=True)
    assert switch.start() is switch
    expected = "win32-poll" if sys.platform == "win32" else "interrupt-only"
    assert switch.driver == expected
    assert switch._listener is None


def test_kill_switch_poll_returns_false_when_key_query_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_query(vk: int) -> int:
        raise OSError("user32 unavailable")

    fake_windll = SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=broken_query))
    monkeypatch.setattr(safety.ctypes, "windll", fake_windll, raising=False)

    switch = KillSwitch("esc", enabled=True, prefer_pynput=False)
    switch.driver = "win32-poll"
    switch._vk = 0x1B

    assert switch.poll() is False
    assert switch.triggered is False


def test_kill_switch_poll_ignores_low_bit_and_latches_high_bit(monkeypatch: pytest.MonkeyPatch) -> None:
    states = [0x0001, 0x8000, 0x0000]
    calls: list[int] = []

    def query(vk: int) -> int:
        calls.append(vk)
        return states.pop(0)

    fake_windll = SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=query))
    monkeypatch.setattr(safety.ctypes, "windll", fake_windll, raising=False)

    switch = KillSwitch("esc", enabled=True, prefer_pynput=False)
    switch.driver = "win32-poll"
    switch._vk = 0x1B

    assert switch.poll() is False
    assert switch.triggered is False
    assert switch.poll() is True
    assert switch.triggered is True
    assert switch.poll() is True
    assert switch.poll() is True
    assert calls == [0x1B, 0x1B]


def test_kill_switch_disabled_start_ignores_trigger_and_reset_clears_latch() -> None:
    switch = KillSwitch("esc", enabled=False)
    assert switch.start() is switch
    assert switch.driver == "disabled"
    assert switch.poll() is False

    switch.trigger()
    assert switch.triggered is True
    assert switch.poll() is True

    switch.reset()
    assert switch.triggered is False
    assert switch.poll() is False


def test_kill_switch_stop_ignores_listener_errors() -> None:
    class FailingListener:
        def stop(self) -> None:
            raise RuntimeError("already gone")

    switch = KillSwitch("esc")
    switch._listener = FailingListener()

    switch.stop()
    assert switch._listener is None

def test_kill_switch_context_manager_starts_listener_and_stops_it_on_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    class RecordingListener:
        instances: list["RecordingListener"] = []

        def __init__(self, on_press):
            self.on_press = on_press
            self.daemon = False
            self.started = False
            self.stopped = False
            RecordingListener.instances.append(self)

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True

    esc_key = object()
    fake_key = SimpleNamespace(esc=esc_key)
    fake_module = SimpleNamespace(
        keyboard=SimpleNamespace(Key=fake_key, Listener=lambda *, on_press: RecordingListener(on_press))
    )
    monkeypatch.setitem(sys.modules, "pynput", fake_module)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("esc", enabled=True)
    with switch as entered:
        assert entered is switch
        assert switch.driver == "pynput-listener"
        listener = RecordingListener.instances[0]
        assert listener.started is True
        assert listener.daemon is True
        assert switch.poll() is False

        listener.on_press(object())
        assert switch.triggered is False
        listener.on_press(esc_key)
        assert switch.triggered is True

    assert listener.stopped is True
    assert switch._listener is None

def test_kill_switch_poll_returns_false_for_enabled_non_polling_driver() -> None:
    switch = KillSwitch("esc", enabled=True, prefer_pynput=False)
    switch.driver = "interrupt-only"
    switch._vk = 0x1B

    assert switch.poll() is False
    assert switch.triggered is False

def test_kill_switch_disabled_start_never_probes_pynput(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_probed(name: str) -> object:
        raise AssertionError("find_spec should not be called when the kill switch is disabled")

    monkeypatch.setattr(safety.importlib.util, "find_spec", fail_if_probed)

    switch = KillSwitch("esc", enabled=False)
    assert switch.start() is switch
    assert switch.driver == "disabled"
    assert switch._listener is None


def test_kill_switch_uses_interrupt_only_on_non_windows_without_pynput(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(safety.sys, "platform", "linux")

    switch = KillSwitch("f12", enabled=True, prefer_pynput=False)
    assert switch.start() is switch
    assert switch.driver == "interrupt-only"
    assert switch._listener is None
    assert switch.poll() is False
    assert switch.triggered is False


def test_kill_switch_falls_back_when_pynput_lacks_configured_key(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[object] = []

    def listener_factory(*, on_press):
        created.append(on_press)
        raise AssertionError("listener must not be created when the key is missing")

    fake_key = SimpleNamespace(esc=object())
    fake_module = SimpleNamespace(keyboard=SimpleNamespace(Key=fake_key, Listener=listener_factory))
    monkeypatch.setitem(sys.modules, "pynput", fake_module)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("f12", enabled=True)
    assert switch.start() is switch
    expected = "win32-poll" if sys.platform == "win32" else "interrupt-only"
    assert switch.driver == expected
    assert switch._listener is None
    assert created == []
    assert switch.poll() is False


def test_kill_switch_falls_back_when_pynput_import_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    # A ``None`` entry in sys.modules makes ``from pynput import keyboard`` raise ImportError.
    monkeypatch.setitem(sys.modules, "pynput", None)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("esc", enabled=True)
    assert switch.start() is switch
    expected = "win32-poll" if sys.platform == "win32" else "interrupt-only"
    assert switch.driver == expected
    assert switch._listener is None


def test_kill_switch_stop_is_idempotent_and_leaves_listener_cleared() -> None:
    class CountingListener:
        def __init__(self) -> None:
            self.stop_calls = 0

        def stop(self) -> None:
            self.stop_calls += 1

    listener = CountingListener()
    switch = KillSwitch("esc")
    switch._listener = listener

    switch.stop()
    assert listener.stop_calls == 1
    assert switch._listener is None

    switch.stop()
    assert listener.stop_calls == 1


def test_kill_switch_rejects_unsupported_hotkey_at_construction() -> None:
    with pytest.raises(ValueError, match="unsupported kill switch hotkey"):
        KillSwitch("ctrl+q", enabled=True)


def test_kill_switch_poll_skips_windows_query_when_no_vk_is_mapped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []

    def query(vk: int) -> int:
        calls.append(vk)
        return 0x8000

    fake_windll = SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=query))
    monkeypatch.setattr(safety.ctypes, "windll", fake_windll, raising=False)

    switch = KillSwitch("esc", enabled=True, prefer_pynput=False)
    switch.driver = "win32-poll"
    switch._vk = None

    assert switch.poll() is False
    assert switch.triggered is False
    assert calls == []


def test_kill_switch_reset_clears_win32_latch_and_polls_again(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def query(vk: int) -> int:
        calls.append(vk)
        return 0x8000

    fake_windll = SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=query))
    monkeypatch.setattr(safety.ctypes, "windll", fake_windll, raising=False)

    switch = KillSwitch("esc", enabled=True, prefer_pynput=False)
    switch.driver = "win32-poll"
    switch._vk = 0x1B

    assert switch.poll() is True
    assert switch.triggered is True
    switch.reset()
    assert switch.triggered is False
    assert switch.poll() is True
    assert calls == [0x1B, 0x1B]
