"""Windows SendInput driver: move emits one absolute move event."""

from __future__ import annotations

import sys

import pytest

from sayclick.executor import WindowsSendInputDriver

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows SendInput structures only exist on Windows"
)


def test_windows_move_sends_absolute_move_event(monkeypatch: pytest.MonkeyPatch) -> None:
    driver = WindowsSendInputDriver()
    batches: list[list[object]] = []
    monkeypatch.setattr(driver, "_screen_size", lambda: (101, 51))
    monkeypatch.setattr(driver, "_send", lambda inputs: batches.append(list(inputs)))

    driver.move(10, 20)
    assert len(batches) == 1
    assert len(batches[0]) == 1
    event = batches[0][0]
    assert event.type == 0
    assert event.u.mi.dwFlags == 0x0001 | 0x8000
    assert (event.u.mi.dx, event.u.mi.dy) == (6554, 26214)
