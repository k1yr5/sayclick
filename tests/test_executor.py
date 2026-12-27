"""Executor: dry-run, live dispatch via fake driver, kill switch, key parsing."""

from __future__ import annotations

import sys

import pytest

from conftest import FakeClock, FakeDriver, FakeKillSwitch
from sayclick.actions import Action, parse_action
from sayclick.errors import ActionValidationError, ExecutorError, MissingDependencyError
from sayclick.executor import (
    ActionExecutor,
    ExecutionResult,
    WindowsSendInputDriver,
    _token_to_vk,
    available_live_drivers,
    parse_key_combo,
)
from sayclick.safety import KillSwitch


def _executor(driver=None, **kwargs):
    defaults = dict(settle_ms=10, clock=FakeClock().clock, sleeper=lambda s: None)
    defaults.update(kwargs)
    return ActionExecutor(dry_run=False, driver=driver, **defaults)


# ---------------------------------------------------------------------------
# Dry-run
# ---------------------------------------------------------------------------


def test_dry_run_validates_and_describes_every_action_without_driver() -> None:
    def forbidden_factory():
        raise AssertionError("dry-run must never initialize a live driver")

    kill = FakeKillSwitch([True])
    ex = ActionExecutor(dry_run=True, driver_factory=forbidden_factory, kill_switch=kill)
    cases = [
        (
            {"action": "move", "x": 0.42, "y": 0.36},
            1280,
            720,
            (537, 259),
            "would move pointer to (0.42, 0.36) -> pixel (537, 259)",
        ),
        (
            {"action": "click", "x": 0.42, "y": 0.36},
            1280,
            720,
            (537, 259),
            "would click left at (0.42, 0.36) -> pixel (537, 259)",
        ),
        (
            {"action": "click", "x": 0.5, "y": 0.5, "button": "right", "clicks": 2},
            101,
            51,
            (50, 25),
            "would click right x2 at (0.5, 0.5) -> pixel (50, 25)",
        ),
        (
            {"action": "scroll", "x": 0.55, "y": 0.62, "direction": "down", "amount": 3},
            960,
            540,
            (527, 334),
            "would scroll down 3 at (0.55, 0.62) -> pixel (527, 334)",
        ),
        ({"action": "wait", "seconds": 0.5}, 1280, 720, None, "would wait 0.5s"),
        ({"action": "type", "text": "hello"}, 1280, 720, None, 'would type "hello"'),
        ({"action": "key", "key": "ctrl+l"}, 1280, 720, None, "would press ctrl+l"),
    ]
    for data, width, height, pixels, detail in cases:
        result = ex.execute(parse_action(data), width, height)
        assert isinstance(result, ExecutionResult)
        assert result.status == "dry_run"
        assert result.pixels == pixels
        assert result.detail == detail
        assert result.driver == "dry-run"
        assert result.duration_ms == 0.0
    assert kill.calls == 0  # dry-run never polls a kill switch


def test_dry_run_boundary_coordinates_are_valid() -> None:
    ex = ActionExecutor(dry_run=True)
    assert ex.execute(Action(kind="move", x=0.0, y=0.0), 100, 50).pixels == (0, 0)
    assert ex.execute(Action(kind="move", x=1.0, y=1.0), 100, 50).pixels == (99, 49)


# ---------------------------------------------------------------------------
# Live dispatch through a fake driver
# ---------------------------------------------------------------------------


def test_live_actions_dispatch_to_driver_with_pixels() -> None:
    clock = FakeClock()
    driver = FakeDriver()
    switch = FakeKillSwitch()
    ex = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=switch,
        settle_ms=10,
        clock=clock.clock,
        sleeper=clock.sleep,
    )

    move = ex.execute(parse_action({"action": "move", "x": 0.42, "y": 0.36}), 1280, 720)
    assert move.status == "executed"
    assert move.pixels == (537, 259)
    assert move.driver == "fake"
    assert move.detail == "move pointer to (0.42, 0.36) -> pixel (537, 259)"
    assert move.duration_ms == pytest.approx(10.0)
    assert driver.calls[-1] == ("move", 537, 259)

    click = ex.execute(
        parse_action({"action": "click", "x": 0.5, "y": 0.25, "button": "right", "clicks": 2}),
        1280,
        720,
    )
    assert click.status == "executed"
    assert driver.calls[-1] == ("click", 640, 180, "right", 2)

    scroll = ex.execute(
        parse_action({"action": "scroll", "x": 0.55, "y": 0.62, "direction": "up", "amount": 4}),
        1280,
        720,
    )
    assert scroll.status == "executed"
    assert driver.calls[-1] == ("scroll", 703, 446, "up", 4)

    typed = ex.execute(parse_action({"action": "type", "text": "hello world"}), 1280, 720)
    assert typed.status == "executed" and typed.pixels is None
    assert driver.calls[-1] == ("type", "hello world")

    key = ex.execute(parse_action({"action": "key", "key": "ctrl+l"}), 1280, 720)
    assert key.status == "executed" and key.pixels is None
    assert driver.calls[-1] == ("key", "ctrl+l")

    # One settle sleep after each non-wait action, none for wait.
    assert clock.sleeps == [0.01] * 5
    assert switch.calls == 5  # one pre-action poll per execute
    assert len(driver.calls) == 5


def test_live_wait_uses_polling_loop_and_settle_is_skipped() -> None:
    clock = FakeClock()
    driver = FakeDriver()
    switch = FakeKillSwitch()
    ex = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=switch,
        settle_ms=500,
        wait_poll_s=0.05,
        clock=clock.clock,
        sleeper=clock.sleep,
    )
    result = ex.execute(parse_action({"action": "wait", "seconds": 0.2}), 1280, 720)
    assert result.status == "executed"
    assert result.pixels is None
    assert result.detail == "wait 0.2s"
    assert result.duration_ms == pytest.approx(200.0)
    assert driver.calls == []
    assert clock.sleeps == pytest.approx([0.05, 0.05, 0.05, 0.05])
    # 1 pre-action poll + 5 polls inside the wait loop (last finds deadline reached)
    assert switch.calls == 6


def test_live_default_driver_factory_is_lazy_and_called_once() -> None:
    clock = FakeClock()
    created: list[FakeDriver] = []

    def factory():
        driver = FakeDriver(name="lazy-fake")
        created.append(driver)
        return driver

    ex = ActionExecutor(
        dry_run=False,
        driver_factory=factory,
        kill_switch=FakeKillSwitch(),
        settle_ms=0,
        clock=clock.clock,
        sleeper=clock.sleep,
    )
    result = ex.execute(Action(kind="move", x=0.1, y=0.1), 100, 100)
    assert result.status == "executed"
    assert result.driver == "lazy-fake"
    ex.execute(Action(kind="move", x=0.2, y=0.2), 100, 100)
    assert len(created) == 1
    assert created[0].calls == [("move", 10, 10), ("move", 20, 20)]


def test_execution_result_to_dict() -> None:
    result = ExecutionResult(
        status="dry_run", pixels=(403, 194), detail="would move", driver="dry-run", duration_ms=1.23456
    )
    assert result.to_dict() == {
        "status": "dry_run",
        "pixels": [403, 194],
        "detail": "would move",
        "driver": "dry-run",
        "duration_ms": 1.235,
    }
    assert ExecutionResult("executed", None, "x", "d", 0.0).to_dict()["pixels"] is None


# ---------------------------------------------------------------------------
# Kill switch in the executor
# ---------------------------------------------------------------------------


def test_kill_switch_before_action_prevents_driver_call() -> None:
    driver = FakeDriver()
    switch = FakeKillSwitch([True])
    clock = FakeClock()
    ex = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=switch,
        settle_ms=10,
        clock=clock.clock,
        sleeper=clock.sleep,
    )
    result = ex.execute(parse_action({"action": "move", "x": 0.42, "y": 0.36}), 1280, 720)
    assert result.status == "killed"
    assert result.pixels == (537, 259)  # target still reported for transparency
    assert result.detail == "kill switch engaged before action"
    assert result.driver == "fake-kill-switch"
    assert driver.calls == []
    assert clock.sleeps == []
    assert switch.calls == 1


def test_kill_switch_during_wait_stops_promptly() -> None:
    driver = FakeDriver()
    switch = FakeKillSwitch([False, False, True])
    clock = FakeClock()
    ex = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=switch,
        settle_ms=10,
        wait_poll_s=0.05,
        clock=clock.clock,
        sleeper=clock.sleep,
    )
    result = ex.execute(parse_action({"action": "wait", "seconds": 5}), 1280, 720)
    assert result.status == "killed"
    assert "during wait" in result.detail and "5s requested" in result.detail
    assert result.pixels is None
    assert clock.sleeps == pytest.approx([0.05])  # did not wait the full 5 seconds
    assert result.duration_ms == pytest.approx(50.0)
    assert driver.calls == []


def test_kill_switch_can_prevent_missing_driver_error() -> None:
    def no_driver():
        raise MissingDependencyError("no drivers here")

    switch = FakeKillSwitch([True])
    ex = ActionExecutor(dry_run=False, driver_factory=no_driver, kill_switch=switch)
    result = ex.execute(Action(kind="move", x=0.5, y=0.5), 100, 100)
    assert result.status == "killed"


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


def test_driver_exception_is_wrapped_in_executor_error() -> None:
    driver = FakeDriver(fail_on="click")
    clock = FakeClock()
    ex = ActionExecutor(
        dry_run=False,
        driver=driver,
        kill_switch=FakeKillSwitch(),
        settle_ms=0,
        clock=clock.clock,
        sleeper=clock.sleep,
    )
    with pytest.raises(ExecutorError) as excinfo:
        ex.execute(parse_action({"action": "click", "x": 0.5, "y": 0.5}), 100, 100)
    message = str(excinfo.value)
    assert "fake failed to click left at (0.5, 0.5) -> pixel (50, 50)" in message
    assert "simulated click failure" in message


def test_missing_dependency_from_factory_is_preserved() -> None:
    def missing():
        raise MissingDependencyError("install 'sayclick[desktop]'")

    ex = ActionExecutor(
        dry_run=False, driver_factory=missing, kill_switch=FakeKillSwitch(), settle_ms=0
    )
    with pytest.raises(MissingDependencyError, match="sayclick\\[desktop\\]"):
        ex.execute(Action(kind="move", x=0.5, y=0.5), 100, 100)


def test_factory_errors_and_none_driver_are_clean() -> None:
    breach = ActionExecutor(
        dry_run=False,
        driver_factory=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
        kill_switch=FakeKillSwitch(),
        settle_ms=0,
    )
    with pytest.raises(ExecutorError, match="Could not initialize live input driver: boom"):
        breach.execute(Action(kind="move", x=0.5, y=0.5), 100, 100)

    empty = ActionExecutor(
        dry_run=False, driver_factory=lambda: None, kill_switch=FakeKillSwitch(), settle_ms=0
    )
    with pytest.raises(ExecutorError, match="returned None"):
        empty.execute(Action(kind="move", x=0.5, y=0.5), 100, 100)


def test_executor_rejects_invalid_actions_before_execution() -> None:
    ex = ActionExecutor(dry_run=True)
    with pytest.raises(ExecutorError, match="Cannot execute action 'done'"):
        ex.execute(Action(kind="done"), 100, 100)
    with pytest.raises(ExecutorError, match="expects a validated Action"):
        ex.execute({"action": "move"}, 100, 100)  # type: ignore[arg-type]
    with pytest.raises(ActionValidationError, match="outside normalized bounds"):
        ex.execute(Action(kind="move", x=1.5, y=0.5), 100, 100)
    with pytest.raises(ActionValidationError, match="width must be a positive integer"):
        ex.execute(Action(kind="move", x=0.5, y=0.5), 0, 100)


def test_executor_constructor_validation() -> None:
    for bad in (-1, 10001, True, 1.5):
        with pytest.raises(ValueError, match="settle_ms"):
            ActionExecutor(settle_ms=bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="wait_poll_s"):
        ActionExecutor(wait_poll_s=0)


# ---------------------------------------------------------------------------
# KillSwitch class and key helpers
# ---------------------------------------------------------------------------


def test_kill_switch_disabled_by_default() -> None:
    switch = KillSwitch("esc")
    assert switch.start() is switch
    assert switch.driver == "disabled"
    assert switch.poll() is False
    assert switch.triggered is False
    switch.trigger()
    assert switch.triggered is True
    assert switch.poll() is True
    switch.reset()
    assert switch.poll() is False
    switch.stop()
    switch.stop()  # idempotent


def test_kill_switch_enabled_without_pynput() -> None:
    switch = KillSwitch("F9", enabled=True, prefer_pynput=False)
    assert switch.hotkey == "f9"
    switch.start()
    if sys.platform == "win32":
        assert switch.driver == "win32-poll"
    else:
        assert switch.driver == "interrupt-only"
    switch.trigger()
    assert switch.poll() is True
    switch.stop()


def test_kill_switch_default_pynput_lookup_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    from sayclick import safety

    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: None)
    switch = KillSwitch("esc", enabled=True)
    switch.start()
    expected = "win32-poll" if sys.platform == "win32" else "interrupt-only"
    assert switch.driver == expected
    switch.trigger()
    assert switch.poll() is True
    switch.stop()

def test_kill_switch_pynput_missing_target_key_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from sayclick import safety

    fake_module = SimpleNamespace(
        keyboard=SimpleNamespace(Key=SimpleNamespace(f9=object()), Listener=object)
    )
    monkeypatch.setitem(sys.modules, "pynput", fake_module)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("esc", enabled=True)
    switch.start()
    expected = "win32-poll" if sys.platform == "win32" else "interrupt-only"
    assert switch.driver == expected
    assert switch._listener is None
    switch.stop()


def test_kill_switch_pynput_listener_triggers_only_on_target_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from sayclick import safety

    class FakeListener:
        def __init__(self, on_press):
            self.on_press = on_press
            self.daemon = False
            self.started = False
            self.stopped = False

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True

    fake_key = SimpleNamespace(esc=object(), f9=object())

    def listener_factory(*, on_press):
        return FakeListener(on_press)

    fake_module = SimpleNamespace(
        keyboard=SimpleNamespace(Key=fake_key, Listener=listener_factory)
    )
    monkeypatch.setitem(sys.modules, "pynput", fake_module)
    monkeypatch.setattr(safety.importlib.util, "find_spec", lambda name: object())

    switch = KillSwitch("esc", enabled=True)
    assert switch.start() is switch
    assert switch.driver == "pynput-listener"
    listener = switch._listener
    assert isinstance(listener, FakeListener)
    assert listener.started is True and listener.daemon is True
    listener.on_press(object())
    assert switch.poll() is False
    listener.on_press(fake_key.esc)
    assert switch.triggered is True and switch.poll() is True
    switch.stop()
    assert listener.stopped is True
    assert switch._listener is None


def test_kill_switch_rejects_unknown_hotkey() -> None:
    with pytest.raises(ValueError, match="unsupported kill switch hotkey"):
        KillSwitch("ctrl+q")


def test_kill_switch_context_manager() -> None:
    with KillSwitch("esc", enabled=False) as switch:
        assert switch.driver == "disabled"
        switch.trigger()
        assert switch.poll() is True


def test_parse_key_combo() -> None:
    assert parse_key_combo("ctrl+l") == (["ctrl"], "l")
    assert parse_key_combo(" Ctrl + Shift + T ") == (["ctrl", "shift"], "t")
    assert parse_key_combo("enter") == ([], "enter")
    assert parse_key_combo("cmd+space") == (["win"], "space")
    assert parse_key_combo("control+escape") == (["ctrl"], "esc")
    assert parse_key_combo("pgdn") == ([], "pagedown")
    assert parse_key_combo("DELETE") == ([], "delete")
    for bad in ("", "   ", "ctrl+", "+l", "ctrl++l", None):
        with pytest.raises(ExecutorError, match="key combo|invalid key combo"):
            parse_key_combo(bad)  # type: ignore[arg-type]


def test_token_to_vk_mappings() -> None:
    assert _token_to_vk("ctrl") == 0x11
    assert _token_to_vk("shift") == 0x10
    assert _token_to_vk("alt") == 0x12
    assert _token_to_vk("enter") == 0x0D
    assert _token_to_vk("esc") == 0x1B
    assert _token_to_vk("pageup") == 0x21
    assert _token_to_vk("f12") == 0x7B
    assert _token_to_vk("a") == 0x41
    assert _token_to_vk("7") == 0x37
    assert _token_to_vk("/") == 0xBF
    with pytest.raises(ExecutorError, match="unsupported key"):
        _token_to_vk("nope")


def test_available_live_drivers_reports_platform_driver() -> None:
    drivers = available_live_drivers()
    assert isinstance(drivers, list)
    assert set(drivers) <= {"pyautogui", "pynput", "windows-sendinput"}
    if sys.platform == "win32":
        assert "windows-sendinput" in drivers
    else:
        assert "windows-sendinput" not in drivers


@pytest.mark.skipif(sys.platform == "win32", reason="only checks the non-Windows guard")
def test_windows_sendinput_driver_guard_off_windows() -> None:
    with pytest.raises(ExecutorError, match="only available on Windows"):
        WindowsSendInputDriver()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows SendInput structures only exist on Windows")
def test_windows_sendinput_driver_helpers_without_sending_input() -> None:
    driver = WindowsSendInputDriver()
    assert driver.name == "windows-sendinput"
    assert driver._absolute(0, 0) == (0, 0)
    assert driver._absolute(10**9, 10**9) == (65535, 65535)

    events = driver._line("a\n\t")
    assert len(events) == 6  # 'a' down/up + enter down/up + tab down/up
    assert events[0].type == 1
    assert events[0].u.ki.dwFlags == 0x0004  # KEYEVENTF_UNICODE
    assert events[0].u.ki.wScan == ord("a")
    assert events[2].u.ki.wVk == 0x0D and events[2].u.ki.dwFlags == 0
    assert events[3].u.ki.wVk == 0x0D and events[3].u.ki.dwFlags == 0x0002  # key up

    # A non-BMP character is encoded as a UTF-16 surrogate pair (4 events) and
    # stays together in a single _char_events batch.
    emoji_events = driver._char_events("\U0001F600")
    assert len(emoji_events) == 4
    assert all(e.u.ki.dwFlags & 0x0004 for e in emoji_events)

    mouse = driver._mouse_event(0x0800, data=-120)
    assert mouse.type == 0
    assert mouse.u.mi.dwFlags == 0x0800
    assert mouse.u.mi.mouseData == (2**32 - 120)
    keyup = driver._key_event(vk=0x1B, flags=0x0002)
    assert keyup.u.ki.wVk == 0x1B and keyup.u.ki.dwFlags == 0x0002


@pytest.mark.skipif(sys.platform != "win32", reason="Windows SendInput structures only exist on Windows")
def test_windows_sendinput_driver_builds_click_scroll_key_and_typed_batches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = WindowsSendInputDriver()
    batches: list[list[object]] = []
    monkeypatch.setattr(driver, "_screen_size", lambda: (101, 51))
    monkeypatch.setattr(driver, "_send", lambda inputs: batches.append(list(inputs)))

    # Right double-click: one absolute move followed by two down/up pairs.
    driver.click(10, 20, "right", 2)
    assert len(batches) == 1
    click_events = batches[-1]
    assert len(click_events) == 5
    move = click_events[0]
    assert move.type == 0
    assert move.u.mi.dwFlags == 0x0001 | 0x8000
    assert (move.u.mi.dx, move.u.mi.dy) == (6554, 26214)
    assert [event.u.mi.dwFlags for event in click_events[1:]] == [0x0008, 0x0010, 0x0008, 0x0010]

    # Scroll direction sets the sign of the wheel delta.
    driver.scroll(10, 20, "down", 3)
    wheel_down = batches[-1][-1]
    assert wheel_down.u.mi.dwFlags == 0x0800
    assert wheel_down.u.mi.mouseData == (2**32 - 360)
    driver.scroll(10, 20, "up", 2)
    wheel_up = batches[-1][-1]
    assert wheel_up.u.mi.dwFlags == 0x0800
    assert wheel_up.u.mi.mouseData == 240

    # Modifiers are released in reverse order after the target key.
    driver.press_key("ctrl+shift+t")
    key_events = batches[-1]
    assert [event.u.ki.wVk for event in key_events] == [0x11, 0x10, 0x54, 0x54, 0x10, 0x11]
    assert [event.u.ki.dwFlags for event in key_events] == [0, 0, 0, 0x0002, 0x0002, 0x0002]

    # 33 emoji produce 132 unicode events: a full 128-event batch plus 4 left
    # over, with each surrogate pair kept together inside a single batch.
    batches.clear()
    driver.type_text("\U0001F600" * 33)
    assert [len(batch) for batch in batches] == [128, 4]
    assert all(event.u.ki.dwFlags & 0x0004 for batch in batches for event in batch)
    assert [event.u.ki.wScan for event in batches[0][:4]] == [0xD83D, 0xD83D, 0xDE00, 0xDE00]
    assert [event.u.ki.wScan for event in batches[1]] == [0xD83D, 0xD83D, 0xDE00, 0xDE00]

    driver.type_text("")
    assert len(batches) == 2
