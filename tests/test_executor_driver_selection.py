"""Live driver selection: preference order, fallbacks and aggregate errors."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from sayclick import executor as executor_module
from sayclick.errors import MissingDependencyError
from sayclick.executor import available_live_drivers, select_live_driver

def install_probe(
    monkeypatch: pytest.MonkeyPatch, available: set[str], platform: str
) -> None:
    def fake_find_spec(name: str) -> Any:
        return object() if name in available else None

    monkeypatch.setattr(
        executor_module, "importlib", SimpleNamespace(util=SimpleNamespace(find_spec=fake_find_spec))
    )
    monkeypatch.setattr(executor_module.sys, "platform", platform)

def factory(result: Any) -> Any:
    if isinstance(result, BaseException):
        def boom() -> Any:
            raise result
        return boom
    return lambda: result

def test_pyautogui_is_preferred_when_it_initializes(monkeypatch: pytest.MonkeyPatch) -> None:
    install_probe(monkeypatch, {"pyautogui", "pynput"}, "linux")
    preferred = object()
    monkeypatch.setattr(executor_module, "PyAutoGuiDriver", factory(preferred))
    monkeypatch.setattr(executor_module, "PynputDriver", factory(AssertionError("must not be tried")))
    assert select_live_driver() is preferred

def test_broken_pyautogui_falls_back_to_pynput(monkeypatch: pytest.MonkeyPatch) -> None:
    install_probe(monkeypatch, {"pyautogui", "pynput"}, "linux")
    pynput = object()
    monkeypatch.setattr(
        executor_module, "PyAutoGuiDriver", factory(RuntimeError("pyautogui broken: no $DISPLAY"))
    )
    monkeypatch.setattr(executor_module, "PynputDriver", factory(pynput))
    assert select_live_driver() is pynput

def test_windows_sendinput_is_last_resort_on_win32(monkeypatch: pytest.MonkeyPatch) -> None:
    install_probe(monkeypatch, {"pyautogui", "pynput"}, "win32")
    sendinput = object()
    monkeypatch.setattr(executor_module, "PyAutoGuiDriver", factory(OSError("headless pyautogui")))
    monkeypatch.setattr(executor_module, "PynputDriver", factory(OSError("headless pynput")))
    monkeypatch.setattr(executor_module, "WindowsSendInputDriver", factory(sendinput))
    assert select_live_driver() is sendinput

def test_all_driver_failures_are_listed_in_the_error(monkeypatch: pytest.MonkeyPatch) -> None:
    install_probe(monkeypatch, {"pyautogui", "pynput"}, "win32")
    monkeypatch.setattr(executor_module, "PyAutoGuiDriver", factory(OSError("headless pyautogui")))
    monkeypatch.setattr(executor_module, "PynputDriver", factory(OSError("headless pynput")))
    monkeypatch.setattr(executor_module, "WindowsSendInputDriver", factory(OSError("headless win32")))

    with pytest.raises(MissingDependencyError) as excinfo:
        select_live_driver()
    message = str(excinfo.value)
    assert "No live input driver is available." in message
    assert "pyautogui: OSError: headless pyautogui" in message
    assert "pynput: OSError: headless pynput" in message
    assert "windows-sendinput: OSError: headless win32" in message
    assert "pip install 'sayclick[desktop]'" in message
    assert "--dry-run" in message and "--mock" in message

def test_missing_extras_off_windows_gives_plain_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    install_probe(monkeypatch, set(), "linux")
    monkeypatch.setattr(
        executor_module, "WindowsSendInputDriver", factory(AssertionError("must not be tried"))
    )
    with pytest.raises(MissingDependencyError) as excinfo:
        select_live_driver()
    message = str(excinfo.value)
    assert message.startswith("No live input driver is available. Install the desktop extras")
    assert "Tried:" not in message

def test_available_drivers_follow_probe_and_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    install_probe(monkeypatch, {"pyautogui"}, "linux")
    assert available_live_drivers() == ["pyautogui"]

    install_probe(monkeypatch, set(), "win32")
    assert available_live_drivers() == ["windows-sendinput"]

    install_probe(monkeypatch, {"pyautogui", "pynput"}, "win32")
    assert available_live_drivers() == ["pyautogui", "pynput", "windows-sendinput"]
