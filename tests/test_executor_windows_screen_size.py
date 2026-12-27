"""Windows SendInput driver: primary monitor metric validation."""

from __future__ import annotations

import sys

import pytest

from sayclick.errors import ExecutorError
from sayclick.executor import WindowsSendInputDriver

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows SendInput structures only exist on Windows"
)


class _FakeUser32:
    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height

    def GetSystemMetrics(self, index: int) -> int:
        return self.width if index == 0 else self.height


@pytest.mark.parametrize(("width", "height"), [(0, 1080), (1920, 0), (-1, 1080)])
def test_windows_screen_size_rejects_non_positive_monitor(
    monkeypatch: pytest.MonkeyPatch, width: int, height: int
) -> None:
    driver = WindowsSendInputDriver()
    monkeypatch.setattr(driver, "_user32", _FakeUser32(width, height))
    with pytest.raises(ExecutorError, match="no interactive desktop / primary monitor reported"):
        driver._screen_size()


def test_windows_screen_size_returns_primary_monitor_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = WindowsSendInputDriver()
    monkeypatch.setattr(driver, "_user32", _FakeUser32(1920, 1080))
    assert driver._screen_size() == (1920, 1080)
