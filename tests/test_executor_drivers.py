"""Translation logic of the pyautogui and pynput live drivers, via fake backends."""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from sayclick.errors import ExecutorError
from sayclick.executor import PyAutoGuiDriver, PynputDriver

class FakeGui:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.FAILSAFE = False
        self.PAUSE = 0.0

    def moveTo(self, x: int, y: int, duration: float = 0) -> None:
        self.calls.append(("moveTo", x, y, duration))

    def click(self, **kwargs: Any) -> None:
        self.calls.append(("click", kwargs))

    def scroll(self, amount: int) -> None:
        self.calls.append(("scroll", amount))

    def press(self, key: str) -> None:
        self.calls.append(("press", key))

    def write(self, text: str, interval: float = 0) -> None:
        self.calls.append(("write", text, interval))

    def hotkey(self, *keys: str) -> None:
        self.calls.append(("hotkey", keys))

@pytest.fixture
def pyautogui_driver(monkeypatch: pytest.MonkeyPatch) -> tuple[PyAutoGuiDriver, FakeGui]:
    gui = FakeGui()
    monkeypatch.setitem(sys.modules, "pyautogui", gui)
    return PyAutoGuiDriver(), gui

def test_pyautogui_init_enables_failsafe_and_low_pause(
    pyautogui_driver: tuple[PyAutoGuiDriver, FakeGui],
) -> None:
    driver, gui = pyautogui_driver
    assert gui.FAILSAFE is True
    assert gui.PAUSE == 0.05
    assert driver.name == "pyautogui"

def test_pyautogui_move_click_scroll_translation(
    pyautogui_driver: tuple[PyAutoGuiDriver, FakeGui],
) -> None:
    driver, gui = pyautogui_driver
    driver.move(10, 20)
    driver.click(10, 20, "right", 1)
    driver.click(10, 20, "left", 3)
    driver.scroll(5, 6, "up", 4)
    driver.scroll(5, 6, "down", 2)
    assert gui.calls == [
        ("moveTo", 10, 20, 0),
        ("click", {"x": 10, "y": 20, "button": "right", "clicks": 1, "interval": 0}),
        ("click", {"x": 10, "y": 20, "button": "left", "clicks": 3, "interval": 0.08}),
        ("moveTo", 5, 6, 0),
        ("scroll", 4),
        ("moveTo", 5, 6, 0),
        ("scroll", -2),
    ]

def test_pyautogui_type_text_splits_newlines_and_tabs(
    pyautogui_driver: tuple[PyAutoGuiDriver, FakeGui],
) -> None:
    driver, gui = pyautogui_driver
    driver.type_text("a\tb\n\tc\n")
    assert gui.calls == [
        ("write", "a", 0.01),
        ("press", "tab"),
        ("write", "b", 0.01),
        ("press", "enter"),
        ("press", "tab"),
        ("write", "c", 0.01),
        ("press", "enter"),
    ]

def test_pyautogui_press_key_combos_and_rejections(
    pyautogui_driver: tuple[PyAutoGuiDriver, FakeGui],
) -> None:
    driver, gui = pyautogui_driver
    driver.press_key("ctrl+shift+t")
    driver.press_key("ctrl+enter")
    driver.press_key("esc")
    assert gui.calls == [
        ("hotkey", ("ctrl", "shift", "t")),
        ("hotkey", ("ctrl", "enter")),
        ("press", "esc"),
    ]

    with pytest.raises(ExecutorError, match="cannot hold non-modifier key 'a'"):
        driver.press_key("ctrl+a+b")
    with pytest.raises(ExecutorError, match="does not support key 'unknownkey'"):
        driver.press_key("ctrl+unknownkey")
    assert len(gui.calls) == 3  # rejected combos send no input

class FakeKeyboard:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.fail_press_after: int | None = None
        self._presses = 0

    def press(self, key: Any) -> None:
        self._presses += 1
        if self.fail_press_after is not None and self._presses > self.fail_press_after:
            raise RuntimeError("simulated key press failure")
        self.calls.append(("press", key))

    def release(self, key: Any) -> None:
        self.calls.append(("release", key))

    def type(self, text: str) -> None:
        self.calls.append(("type", text))

class FakeMouse:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self._position: tuple[int, int] | None = None

    @property
    def position(self) -> tuple[int, int] | None:
        return self._position

    @position.setter
    def position(self, value: tuple[int, int]) -> None:
        self._position = value
        self.calls.append(("position", value))

    def click(self, button: Any, count: int = 1) -> None:
        self.calls.append(("click", button, count))

    def scroll(self, dx: int, dy: int) -> None:
        self.calls.append(("scroll", dx, dy))

class KeyNamespace:
    def __getattr__(self, name: str) -> str:
        return f"Key.{name}"

@pytest.fixture
def pynput_driver(monkeypatch: pytest.MonkeyPatch) -> tuple[PynputDriver, FakeKeyboard, FakeMouse]:
    keyboard = FakeKeyboard()
    mouse = FakeMouse()
    pynput = types.ModuleType("pynput")
    keyboard_module = types.ModuleType("pynput.keyboard")
    mouse_module = types.ModuleType("pynput.mouse")
    keyboard_module.Controller = lambda: keyboard  # type: ignore[attr-defined]
    keyboard_module.Key = KeyNamespace()  # type: ignore[attr-defined]
    mouse_module.Controller = lambda: mouse  # type: ignore[attr-defined]
    mouse_module.Button = types.SimpleNamespace(left="left", right="right", middle="middle")  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pynput", pynput)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", keyboard_module)
    monkeypatch.setitem(sys.modules, "pynput.mouse", mouse_module)
    return PynputDriver(), keyboard, mouse

def test_pynput_move_click_scroll_and_type(
    pynput_driver: tuple[PynputDriver, FakeKeyboard, FakeMouse],
) -> None:
    driver, keyboard, mouse = pynput_driver
    driver.move(3, 4)
    driver.click(3, 4, "middle", 2)
    driver.scroll(7, 8, "up", 5)
    driver.scroll(7, 8, "down", 5)
    driver.type_text("héllo")
    assert mouse.calls == [
        ("position", (3, 4)),
        ("position", (3, 4)),
        ("click", "middle", 2),
        ("position", (7, 8)),
        ("scroll", 0, 5),
        ("position", (7, 8)),
        ("scroll", 0, -5),
    ]
    assert keyboard.calls == [("type", "héllo")]

def test_pynput_press_key_holds_and_releases_modifiers_in_order(
    pynput_driver: tuple[PynputDriver, FakeKeyboard, FakeMouse],
) -> None:
    driver, keyboard, _mouse = pynput_driver
    driver.press_key("ctrl+shift+t")
    driver.press_key("f12")
    assert keyboard.calls == [
        ("press", "Key.ctrl"),
        ("press", "Key.shift"),
        ("press", "t"),
        ("release", "t"),
        ("release", "Key.shift"),
        ("release", "Key.ctrl"),
        ("press", "Key.f12"),
        ("release", "Key.f12"),
    ]

def test_pynput_press_key_releases_held_modifiers_when_key_press_fails(
    pynput_driver: tuple[PynputDriver, FakeKeyboard, FakeMouse],
) -> None:
    driver, keyboard, _mouse = pynput_driver
    keyboard.fail_press_after = 1
    with pytest.raises(RuntimeError, match="simulated key press failure"):
        driver.press_key("ctrl+shift+t")
    assert keyboard.calls == [("press", "Key.ctrl"), ("release", "Key.ctrl")]

def test_pynput_press_key_rejects_bad_combos_and_unknown_keys(
    pynput_driver: tuple[PynputDriver, FakeKeyboard, FakeMouse],
) -> None:
    driver, keyboard, _mouse = pynput_driver
    with pytest.raises(ExecutorError, match="cannot hold non-modifier key 't'"):
        driver.press_key("ctrl+t+u")
    with pytest.raises(ExecutorError, match="does not support key 'unknownkey'"):
        driver.press_key("ctrl+unknownkey")
    assert keyboard.calls == []
