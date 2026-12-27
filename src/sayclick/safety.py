"""Kill switch: Esc by default, via pynput listener or Windows polling.

In live mode the executor polls the kill switch before every action and
during waits. When pynput is installed it registers a global key listener
(cross-platform); on Windows without pynput it polls ``GetAsyncKeyState``
through ctypes. Ctrl+C / SIGINT always remains available as a fallback.
"""

from __future__ import annotations

import ctypes
import importlib.util
import sys
import threading
from typing import Any, Optional

from .hotkeys import PYNPUT_KEY_NAMES, WINDOWS_VK, normalize_kill_key


class KillSwitch:
    """A thread-safe latch triggered by the configured hotkey or ``trigger()``."""

    def __init__(self, hotkey: str = "esc", *, enabled: bool = False, prefer_pynput: bool = True) -> None:
        self.hotkey = normalize_kill_key(hotkey)
        self.enabled = bool(enabled)
        self.prefer_pynput = bool(prefer_pynput)
        self._event = threading.Event()
        self._listener: Any = None
        self.driver = "disabled"
        self._vk: Optional[int] = WINDOWS_VK.get(self.hotkey)

    @property
    def triggered(self) -> bool:
        return self._event.is_set()

    def trigger(self) -> None:
        self._event.set()

    def reset(self) -> None:
        self._event.clear()

    def start(self) -> "KillSwitch":
        if not self.enabled:
            self.driver = "disabled"
            return self
        if self._listener is not None:
            return self
        if self.prefer_pynput and importlib.util.find_spec("pynput") is not None:
            try:
                from pynput import keyboard  # type: ignore[import-not-found]

                target = getattr(keyboard.Key, PYNPUT_KEY_NAMES[self.hotkey], None)
                if target is not None:
                    switch = self

                    def on_press(key: Any) -> None:
                        if key == target:
                            switch._event.set()

                    listener = keyboard.Listener(on_press=on_press)
                    listener.daemon = True
                    listener.start()
                    self._listener = listener
                    self.driver = "pynput-listener"
                    return self
            except Exception:
                self._listener = None
        if sys.platform == "win32" and self._vk is not None:
            self.driver = "win32-poll"
            return self
        self.driver = "interrupt-only"
        return self

    def poll(self) -> bool:
        if self._event.is_set():
            return True
        if self.enabled and self.driver == "win32-poll" and self._vk is not None:
            try:
                state = ctypes.windll.user32.GetAsyncKeyState(self._vk)  # type: ignore[attr-defined]
            except Exception:
                return False
            if state & 0x8000:
                self._event.set()
                return True
        return False

    def stop(self) -> None:
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:  # pragma: no cover - best-effort cleanup
                pass

    def __enter__(self) -> "KillSwitch":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()
