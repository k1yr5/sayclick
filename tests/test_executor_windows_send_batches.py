"""Windows SendInput driver: batch delivery edge cases without real input."""

from __future__ import annotations

import sys

import pytest

from sayclick.executor import WindowsSendInputDriver

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows SendInput structures only exist on Windows"
)


class _FakeUser32:
    def __init__(self, sent: int | None = None) -> None:
        self.sent = sent
        self.calls: list[tuple[int, object, int]] = []

    def SendInput(self, count: int, array: object, size: int) -> int:
        self.calls.append((count, array, size))
        return count if self.sent is None else self.sent


def test_windows_sendinput_send_handles_empty_success_and_short_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = WindowsSendInputDriver()

    empty = _FakeUser32()
    monkeypatch.setattr(driver, "_user32", empty)
    driver._send([])
    assert empty.calls == []

    ok = _FakeUser32()
    monkeypatch.setattr(driver, "_user32", ok)
    events = [driver._mouse_event(0)]
    driver._send(events)
    assert len(ok.calls) == 1
    count, array, size = ok.calls[0]
    assert count == 1 and len(array) == 1 and size > 0

    short = _FakeUser32(sent=0)
    monkeypatch.setattr(driver, "_user32", short)
    monkeypatch.setattr("sayclick.executor.ctypes.get_last_error", lambda: 87)
    with pytest.raises(OSError) as excinfo:
        driver._send(events)
    assert "SendInput delivered 0 of 1 input events" in str(excinfo.value)
    assert "winerror 87" in str(excinfo.value)
