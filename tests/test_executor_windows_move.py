"""Windows SendInput driver: move batches and coordinate clamping without real input."""

from __future__ import annotations

import sys

import pytest

from sayclick.executor import WindowsSendInputDriver

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows SendInput structures only exist on Windows"
)


def test_windows_move_sends_one_absolute_mouse_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = WindowsSendInputDriver()
    batches: list[list[object]] = []
    monkeypatch.setattr(driver, "_screen_size", lambda: (101, 51))
    monkeypatch.setattr(driver, "_send", lambda inputs: batches.append(list(inputs)))

    driver.move(10, 20)

    assert len(batches) == 1
    events = batches[0]
    assert len(events) == 1
    event = events[0]
    assert event.type == 0
    assert event.u.mi.dwFlags == 0x0001 | 0x8000
    assert (event.u.mi.dx, event.u.mi.dy) == (6554, 26214)


@pytest.mark.parametrize(
    ("x", "y", "expected"),
    [
        (0, 0, (0, 0)),
        (100, 50, (65535, 65535)),
        (-5, 9999, (0, 65535)),
        (9999, -5, (65535, 0)),
    ],
)
def test_windows_move_clamps_coordinates_to_the_screen(
    monkeypatch: pytest.MonkeyPatch, x: int, y: int, expected: tuple[int, int]
) -> None:
    driver = WindowsSendInputDriver()
    batches: list[list[object]] = []
    monkeypatch.setattr(driver, "_screen_size", lambda: (101, 51))
    monkeypatch.setattr(driver, "_send", lambda inputs: batches.append(list(inputs)))

    driver.move(x, y)

    move = batches[0][0].u.mi
    assert (move.dx, move.dy) == expected


def test_windows_move_on_a_one_pixel_screen_avoids_division_by_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver = WindowsSendInputDriver()
    batches: list[list[object]] = []
    monkeypatch.setattr(driver, "_screen_size", lambda: (1, 1))
    monkeypatch.setattr(driver, "_send", lambda inputs: batches.append(list(inputs)))

    driver.move(0, 0)

    assert len(batches) == 1
    assert (batches[0][0].u.mi.dx, batches[0][0].u.mi.dy) == (0, 0)
