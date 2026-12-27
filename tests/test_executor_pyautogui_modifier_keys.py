"""PyAutoGUI driver: a modifier key used on its own."""

from __future__ import annotations

import sys
from typing import Any

import pytest

from sayclick.executor import PyAutoGuiDriver


class _FakeGui:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.FAILSAFE = False
        self.PAUSE = 0.0

    def press(self, key: str) -> None:
        self.calls.append(("press", key))

    def hotkey(self, *keys: str) -> None:
        self.calls.append(("hotkey", keys))


@pytest.fixture
def driver(monkeypatch: pytest.MonkeyPatch) -> tuple[PyAutoGuiDriver, _FakeGui]:
    gui = _FakeGui()
    monkeypatch.setitem(sys.modules, "pyautogui", gui)
    return PyAutoGuiDriver(), gui


def test_pyautogui_press_key_accepts_a_modifier_as_the_only_key(
    driver: tuple[PyAutoGuiDriver, _FakeGui],
) -> None:
    drv, gui = driver
    drv.press_key("ctrl")
    drv.press_key("shift")
    assert gui.calls == [("press", "ctrl"), ("press", "shift")]


def test_pyautogui_press_key_maps_win_modifier_to_command_on_macos(
    driver: tuple[PyAutoGuiDriver, _FakeGui], monkeypatch: pytest.MonkeyPatch
) -> None:
    drv, gui = driver
    monkeypatch.setattr(sys, "platform", "darwin")
    drv.press_key("win")
    drv.press_key("ctrl+win")
    assert gui.calls == [("press", "command"), ("hotkey", ("ctrl", "command"))]
