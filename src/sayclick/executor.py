"""Action executor: validated dry-run simulation or live OS input.

Live driver preference:
1. ``pyautogui`` when installed
2. ``pynput`` when installed
3. pure ctypes ``SendInput`` on Windows
4. clean ``MissingDependencyError`` elsewhere

Dry-run never imports or initializes a live driver and never touches input.
"""

from __future__ import annotations

import ctypes
import importlib.util
import sys
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .actions import (
    EXECUTABLE_ACTIONS,
    Action,
    describe_action,
    resolve_pixel,
)
from .errors import ExecutorError, MissingDependencyError
from .hotkeys import WINDOWS_VK

# ---------------------------------------------------------------------------
# Key-combo parsing shared by drivers
# ---------------------------------------------------------------------------

_KEY_ALIASES: dict[str, str] = {
    "control": "ctrl",
    "ctl": "ctrl",
    "escape": "esc",
    "return": "enter",
    "del": "delete",
    "ins": "insert",
    "pgup": "pageup",
    "page_up": "pageup",
    "pgdn": "pagedown",
    "page_down": "pagedown",
    "arrowup": "up",
    "arrowdown": "down",
    "arrowleft": "left",
    "arrowright": "right",
    "option": "alt",
    "super": "win",
    "meta": "win",
    "command": "win",
    "cmd": "win",
    "spacebar": "space",
    "prtsc": "printscreen",
    "print": "printscreen",
    "caps": "capslock",
}

_PYAUTOGUI_SPECIAL_KEYS = frozenset(
    {
        "enter",
        "tab",
        "esc",
        "space",
        "backspace",
        "delete",
        "insert",
        "home",
        "end",
        "pageup",
        "pagedown",
        "up",
        "down",
        "left",
        "right",
        "capslock",
        "printscreen",
    }
    | {f"f{number}" for number in range(1, 21)}
)

_MODIFIER_TOKENS = frozenset({"ctrl", "shift", "alt", "win"})


def parse_key_combo(combo: str) -> tuple[list[str], str]:
    """Split ``"ctrl+shift+t"`` into normalized ``(["ctrl", "shift"], "t")``."""

    if not isinstance(combo, str) or not combo.strip():
        raise ExecutorError("key combo must not be empty")
    raw_tokens = [token.strip().lower() for token in combo.strip().split("+")]
    if any(not token for token in raw_tokens):
        raise ExecutorError(f"invalid key combo {combo!r}")
    tokens = [_KEY_ALIASES.get(token, token) for token in raw_tokens]
    return tokens[:-1], tokens[-1]


def _named_key_table() -> dict[str, int]:
    table = {
        "ctrl": 0x11,
        "shift": 0x10,
        "alt": 0x12,
        "win": 0x5B,
        "enter": 0x0D,
        "tab": 0x09,
        "esc": 0x1B,
        "space": 0x20,
        "backspace": 0x08,
        "delete": 0x2E,
        "insert": 0x2D,
        "home": 0x24,
        "end": 0x23,
        "pageup": 0x21,
        "pagedown": 0x22,
        "up": 0x26,
        "down": 0x28,
        "left": 0x25,
        "right": 0x27,
        "capslock": 0x14,
        "printscreen": 0x2C,
    }
    for number in range(1, 25):
        table[f"f{number}"] = 0x6F + number
    return table


_NAMED_KEYS = _named_key_table()
_PUNCTUATION_VK = {
    "-": 0xBD,
    "=": 0xBB,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    ";": 0xBA,
    "'": 0xDE,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "`": 0xC0,
}
for _name, _vk in WINDOWS_VK.items():
    if _name not in _NAMED_KEYS:
        _NAMED_KEYS[_name] = _vk


def _token_to_vk(token: str) -> int:
    if token in _NAMED_KEYS:
        return _NAMED_KEYS[token]
    if len(token) == 1:
        if token.isalnum() and token.isascii():
            return ord(token.upper())
        if token in _PUNCTUATION_VK:
            return _PUNCTUATION_VK[token]
    raise ExecutorError(f"unsupported key {token!r}")


# ---------------------------------------------------------------------------
# Live drivers
# ---------------------------------------------------------------------------


class LiveDriver(ABC):
    """High-level input driver interface."""

    name: str = "live"

    @abstractmethod
    def move(self, x: int, y: int) -> None: ...

    @abstractmethod
    def click(self, x: int, y: int, button: str, clicks: int) -> None: ...

    @abstractmethod
    def scroll(self, x: int, y: int, direction: str, amount: int) -> None: ...

    @abstractmethod
    def type_text(self, text: str) -> None: ...

    @abstractmethod
    def press_key(self, combo: str) -> None: ...


class PyAutoGuiDriver(LiveDriver):
    """Live driver backed by pyautogui when installed."""

    name = "pyautogui"

    def __init__(self) -> None:
        import pyautogui  # type: ignore[import-not-found]

        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.05
        self._gui = pyautogui

    def move(self, x: int, y: int) -> None:
        self._gui.moveTo(x, y, duration=0)

    def click(self, x: int, y: int, button: str, clicks: int) -> None:
        self._gui.click(x=x, y=y, button=button, clicks=clicks, interval=0.08 if clicks > 1 else 0)

    def scroll(self, x: int, y: int, direction: str, amount: int) -> None:
        self._gui.moveTo(x, y, duration=0)
        self._gui.scroll(amount if direction == "up" else -amount)

    def type_text(self, text: str) -> None:
        # pyautogui.write handles ASCII reliably; split on newlines/tabs.
        for index, line in enumerate(text.split("\n")):
            if index:
                self._gui.press("enter")
            for tab_index, part in enumerate(line.split("\t")):
                if tab_index:
                    self._gui.press("tab")
                if part:
                    self._gui.write(part, interval=0.01)

    def press_key(self, combo: str) -> None:
        modifiers, key = parse_key_combo(combo)
        mapped_modifiers = []
        for token in modifiers:
            if token not in _MODIFIER_TOKENS:
                raise ExecutorError(f"pyautogui driver cannot hold non-modifier key {token!r}")
            mapped_modifiers.append(
                "command" if token == "win" and sys.platform == "darwin" else token
            )
        if key in _MODIFIER_TOKENS:
            mapped = "command" if key == "win" and sys.platform == "darwin" else key
        elif key in _PYAUTOGUI_SPECIAL_KEYS or len(key) == 1:
            mapped = key
        else:
            raise ExecutorError(f"pyautogui driver does not support key {key!r}")
        if mapped_modifiers:
            self._gui.hotkey(*mapped_modifiers, mapped)
        else:
            self._gui.press(mapped)


_PYNPUT_SPECIAL_ATTRS: dict[str, str] = {
    "enter": "enter",
    "tab": "tab",
    "esc": "esc",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "insert": "insert",
    "home": "home",
    "end": "end",
    "pageup": "page_up",
    "pagedown": "page_down",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "capslock": "caps_lock",
    "printscreen": "print_screen",
    "ctrl": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "win": "cmd",
}
for _number in range(1, 21):
    _PYNPUT_SPECIAL_ATTRS[f"f{_number}"] = f"f{_number}"


class PynputDriver(LiveDriver):
    """Live driver backed by pynput (cross-platform, low-level input)."""

    name = "pynput"

    def __init__(self) -> None:
        from pynput.keyboard import Controller as KeyboardController  # type: ignore[import-not-found]
        from pynput.keyboard import Key as KeyboardKey  # type: ignore[import-not-found]
        from pynput.mouse import Button as MouseButton  # type: ignore[import-not-found]
        from pynput.mouse import Controller as MouseController  # type: ignore[import-not-found]

        self._keyboard = KeyboardController()
        self._mouse = MouseController()
        self._keys = KeyboardKey
        self._buttons = {
            "left": MouseButton.left,
            "right": MouseButton.right,
            "middle": MouseButton.middle,
        }

    def move(self, x: int, y: int) -> None:
        self._mouse.position = (x, y)

    def click(self, x: int, y: int, button: str, clicks: int) -> None:
        self._mouse.position = (x, y)
        self._mouse.click(self._buttons[button], count=clicks)

    def scroll(self, x: int, y: int, direction: str, amount: int) -> None:
        self._mouse.position = (x, y)
        self._mouse.scroll(0, amount if direction == "up" else -amount)

    def type_text(self, text: str) -> None:
        self._keyboard.type(text)

    def _resolve(self, token: str) -> Any:
        attr = _PYNPUT_SPECIAL_ATTRS.get(token)
        if attr is not None:
            value = getattr(self._keys, attr, None)
            if value is not None:
                return value
        if len(token) == 1:
            return token
        raise ExecutorError(f"pynput driver does not support key {token!r}")

    def press_key(self, combo: str) -> None:
        modifiers, key = parse_key_combo(combo)
        for token in modifiers:
            if token not in _MODIFIER_TOKENS:
                raise ExecutorError(f"pynput driver cannot hold non-modifier key {token!r}")
        mod_keys = [self._resolve(token) for token in modifiers]
        key_obj = self._resolve(key)
        pressed: list[Any] = []
        try:
            for modifier in mod_keys:
                self._keyboard.press(modifier)
                pressed.append(modifier)
            self._keyboard.press(key_obj)
            self._keyboard.release(key_obj)
        finally:
            for modifier in reversed(pressed):
                self._keyboard.release(modifier)


if sys.platform == "win32":  # pragma: no cover - exercised on Windows only
    from ctypes import wintypes as _wt

    _ULONG_PTR = ctypes.c_size_t

    class _MouseInput(ctypes.Structure):
        _fields_ = [
            ("dx", _wt.LONG),
            ("dy", _wt.LONG),
            ("mouseData", _wt.DWORD),
            ("dwFlags", _wt.DWORD),
            ("time", _wt.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _KeybdInput(ctypes.Structure):
        _fields_ = [
            ("wVk", _wt.WORD),
            ("wScan", _wt.WORD),
            ("dwFlags", _wt.DWORD),
            ("time", _wt.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _HardwareInput(ctypes.Structure):
        _fields_ = [
            ("uMsg", _wt.DWORD),
            ("wParamL", _wt.WORD),
            ("wParamH", _wt.WORD),
        ]

    class _InputUnion(ctypes.Union):
        _fields_ = [
            ("mi", _MouseInput),
            ("ki", _KeybdInput),
            ("hi", _HardwareInput),
        ]

    class _Input(ctypes.Structure):
        _fields_ = [("type", _wt.DWORD), ("u", _InputUnion)]

    _INPUT_MOUSE = 0
    _INPUT_KEYBOARD = 1
    _MOUSEEVENTF_MOVE = 0x0001
    _MOUSEEVENTF_ABSOLUTE = 0x8000
    _MOUSEEVENTF_WHEEL = 0x0800
    _MOUSEEVENTF_DOWN = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}
    _MOUSEEVENTF_UP = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}
    _KEYEVENTF_KEYUP = 0x0002
    _KEYEVENTF_UNICODE = 0x0004
    _WHEEL_DELTA = 120
else:  # pragma: no cover - placeholders keep names importable off Windows
    _Input = None  # type: ignore[assignment,misc]


class WindowsSendInputDriver(LiveDriver):
    """Pure ctypes SendInput driver for Windows (no third-party packages)."""

    name = "windows-sendinput"

    def __init__(self) -> None:
        if sys.platform != "win32":  # pragma: no cover - OS guard
            raise ExecutorError("WindowsSendInputDriver is only available on Windows")
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(_Input), ctypes.c_int]
        self._user32.SendInput.restype = ctypes.c_uint
        self._user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        self._user32.GetSystemMetrics.restype = ctypes.c_int

    # -- low-level helpers -------------------------------------------------

    def _screen_size(self) -> tuple[int, int]:
        width = int(self._user32.GetSystemMetrics(0))
        height = int(self._user32.GetSystemMetrics(1))
        if width <= 0 or height <= 0:
            raise ExecutorError("no interactive desktop / primary monitor reported")
        return width, height

    @staticmethod
    def _mouse_event(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> Any:
        item = _Input()
        item.type = _INPUT_MOUSE
        item.u.mi = _MouseInput(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
        return item

    @staticmethod
    def _key_event(vk: int = 0, scan: int = 0, flags: int = 0) -> Any:
        item = _Input()
        item.type = _INPUT_KEYBOARD
        item.u.ki = _KeybdInput(vk & 0xFFFF, scan & 0xFFFF, flags, 0, 0)
        return item

    def _send(self, inputs: list[Any]) -> None:
        if not inputs:
            return
        array = (_Input * len(inputs))(*inputs)
        sent = self._user32.SendInput(len(inputs), array, ctypes.sizeof(_Input))
        if sent != len(inputs):
            error = ctypes.get_last_error()
            raise OSError(error, f"SendInput delivered {sent} of {len(inputs)} input events (winerror {error})")

    def _absolute(self, x: int, y: int) -> tuple[int, int]:
        width, height = self._screen_size()
        px = max(0, min(width - 1, int(x)))
        py = max(0, min(height - 1, int(y)))
        abs_x = int(round(px * 65535 / max(1, width - 1)))
        abs_y = int(round(py * 65535 / max(1, height - 1)))
        return abs_x, abs_y

    def _char_events(self, ch: str) -> list[Any]:
        if ch == "\n":
            return [self._key_event(vk=0x0D), self._key_event(vk=0x0D, flags=_KEYEVENTF_KEYUP)]
        if ch == "\t":
            return [self._key_event(vk=0x09), self._key_event(vk=0x09, flags=_KEYEVENTF_KEYUP)]
        events: list[Any] = []
        encoded = ch.encode("utf-16-le")
        for offset in range(0, len(encoded), 2):
            unit = int.from_bytes(encoded[offset : offset + 2], "little")
            events.append(self._key_event(scan=unit, flags=_KEYEVENTF_UNICODE))
            events.append(
                self._key_event(scan=unit, flags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP)
            )
        return events

    def _line(self, text: str) -> list[Any]:
        events: list[Any] = []
        for ch in text:
            events.extend(self._char_events(ch))
        return events

    # -- driver interface --------------------------------------------------

    def move(self, x: int, y: int) -> None:
        abs_x, abs_y = self._absolute(x, y)
        self._send(
            [self._mouse_event(_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE, dx=abs_x, dy=abs_y)]
        )

    def click(self, x: int, y: int, button: str, clicks: int) -> None:
        abs_x, abs_y = self._absolute(x, y)
        down = _MOUSEEVENTF_DOWN[button]
        up = _MOUSEEVENTF_UP[button]
        events = [self._mouse_event(_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE, dx=abs_x, dy=abs_y)]
        for _ in range(clicks):
            events.append(self._mouse_event(down))
            events.append(self._mouse_event(up))
        self._send(events)

    def scroll(self, x: int, y: int, direction: str, amount: int) -> None:
        abs_x, abs_y = self._absolute(x, y)
        delta = amount * _WHEEL_DELTA * (1 if direction == "up" else -1)
        self._send(
            [
                self._mouse_event(_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE, dx=abs_x, dy=abs_y),
                self._mouse_event(_MOUSEEVENTF_WHEEL, data=delta),
            ]
        )

    def type_text(self, text: str) -> None:
        # Send whole characters per batch (never split a surrogate pair) and
        # keep each SendInput call modest in size.
        batch: list[Any] = []
        for ch in text:
            batch.extend(self._char_events(ch))
            if len(batch) >= 128:
                self._send(batch)
                batch = []
        if batch:
            self._send(batch)

    def press_key(self, combo: str) -> None:
        modifiers, key = parse_key_combo(combo)
        events: list[Any] = []
        pressed: list[int] = []
        for token in modifiers:
            vk = _token_to_vk(token)
            events.append(self._key_event(vk=vk))
            pressed.append(vk)
        target = _token_to_vk(key)
        events.append(self._key_event(vk=target))
        events.append(self._key_event(vk=target, flags=_KEYEVENTF_KEYUP))
        for vk in reversed(pressed):
            events.append(self._key_event(vk=vk, flags=_KEYEVENTF_KEYUP))
        self._send(events)


def available_live_drivers() -> list[str]:
    """Names of live drivers importable on this machine (cheap check)."""

    drivers: list[str] = []
    if importlib.util.find_spec("pyautogui") is not None:
        drivers.append("pyautogui")
    if importlib.util.find_spec("pynput") is not None:
        drivers.append("pynput")
    if sys.platform == "win32":
        drivers.append("windows-sendinput")
    return drivers


def select_live_driver() -> LiveDriver:
    """Instantiate the best available live driver, or raise a clean error."""

    failures: list[str] = []
    if importlib.util.find_spec("pyautogui") is not None:
        try:
            return PyAutoGuiDriver()
        except Exception as exc:
            failures.append(f"pyautogui: {type(exc).__name__}: {exc}")
    if importlib.util.find_spec("pynput") is not None:
        try:
            return PynputDriver()
        except Exception as exc:
            failures.append(f"pynput: {type(exc).__name__}: {exc}")
    if sys.platform == "win32":
        try:
            return WindowsSendInputDriver()
        except Exception as exc:
            failures.append(f"windows-sendinput: {type(exc).__name__}: {exc}")
    detail = f" Tried: {'; '.join(failures)}." if failures else ""
    raise MissingDependencyError(
        "No live input driver is available." + detail
        + " Install the desktop extras (pip install 'sayclick[desktop]') or use --dry-run / --mock."
    )


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExecutionResult:
    status: str  # "dry_run" | "executed" | "killed"
    pixels: Optional[tuple[int, int]]
    detail: str
    driver: str
    duration_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "pixels": list(self.pixels) if self.pixels is not None else None,
            "detail": self.detail,
            "driver": self.driver,
            "duration_ms": round(self.duration_ms, 3),
        }


class ActionExecutor:
    """Validates actions against frame bounds and executes (or simulates) them."""

    def __init__(
        self,
        *,
        dry_run: bool = True,
        driver: Optional[Any] = None,
        driver_factory: Optional[Callable[[], Any]] = None,
        kill_switch: Optional[Any] = None,
        settle_ms: int = 250,
        wait_poll_s: float = 0.05,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if isinstance(settle_ms, bool) or not isinstance(settle_ms, int) or not 0 <= settle_ms <= 10000:
            raise ValueError("settle_ms must be an integer between 0 and 10000")
        if wait_poll_s <= 0:
            raise ValueError("wait_poll_s must be positive")
        self.dry_run = bool(dry_run)
        self._driver = driver
        self._driver_factory = driver_factory
        self.kill_switch = kill_switch
        self.settle_s = settle_ms / 1000.0
        self.wait_poll_s = float(wait_poll_s)
        self._clock = clock
        self._sleep = sleeper
        if self.dry_run:
            self.driver_name = "dry-run"
        elif driver is not None:
            self.driver_name = str(getattr(driver, "name", "injected"))
        else:
            self.driver_name = "unresolved"

    def _kill_poll(self) -> bool:
        if self.kill_switch is None:
            return False
        return bool(self.kill_switch.poll())

    def _ensure_driver(self) -> Any:
        if self._driver is not None:
            return self._driver
        try:
            driver = self._driver_factory() if self._driver_factory is not None else select_live_driver()
        except MissingDependencyError:
            raise
        except Exception as exc:
            raise ExecutorError(f"Could not initialize live input driver: {exc}") from exc
        if driver is None:
            raise ExecutorError("Live input driver factory returned None")
        self._driver = driver
        self.driver_name = str(getattr(driver, "name", "injected"))
        return driver

    def _wait_with_kill(self, seconds: float) -> bool:
        """Sleep up to ``seconds``; return True if the kill switch fires."""

        deadline = self._clock() + seconds
        while True:
            if self._kill_poll():
                return True
            remaining = deadline - self._clock()
            if remaining <= 0:
                return False
            self._sleep(min(self.wait_poll_s, remaining))

    def execute(self, action: Action, frame_width: int, frame_height: int) -> ExecutionResult:
        if not isinstance(action, Action):
            raise ExecutorError("ActionExecutor.execute expects a validated Action")
        if action.kind not in EXECUTABLE_ACTIONS:
            raise ExecutorError(f"Cannot execute action {action.kind!r}")
        pixels = resolve_pixel(action, frame_width, frame_height)
        description = describe_action(action, pixels)

        if self.dry_run:
            return ExecutionResult(
                status="dry_run",
                pixels=pixels,
                detail=f"would {description}",
                driver="dry-run",
                duration_ms=0.0,
            )

        start = self._clock()
        if self._kill_poll():
            return ExecutionResult(
                status="killed",
                pixels=pixels,
                detail="kill switch engaged before action",
                driver=str(getattr(self.kill_switch, "driver", "kill-switch")),
                duration_ms=(self._clock() - start) * 1000.0,
            )

        driver = self._ensure_driver()
        try:
            if action.kind == "wait":
                seconds = float(action.seconds or 0.0)
                if self._wait_with_kill(seconds):
                    return ExecutionResult(
                        status="killed",
                        pixels=pixels,
                        detail=f"kill switch engaged during wait ({seconds:g}s requested)",
                        driver=driver.name,
                        duration_ms=(self._clock() - start) * 1000.0,
                    )
            elif action.kind == "move":
                driver.move(pixels[0], pixels[1])
            elif action.kind == "click":
                driver.click(pixels[0], pixels[1], action.button, action.clicks)
            elif action.kind == "scroll":
                driver.scroll(pixels[0], pixels[1], action.direction or "down", action.amount or 1)
            elif action.kind == "type":
                driver.type_text(action.text or "")
            elif action.kind == "key":
                driver.press_key(action.key or "")
        except ExecutorError:
            raise
        except Exception as exc:
            raise ExecutorError(
                f"{driver.name} failed to {description}: {type(exc).__name__}: {exc}"
            ) from exc

        if action.kind != "wait" and self.settle_s > 0:
            self._sleep(self.settle_s)
        return ExecutionResult(
            status="executed",
            pixels=pixels,
            detail=description,
            driver=driver.name,
            duration_ms=(self._clock() - start) * 1000.0,
        )
