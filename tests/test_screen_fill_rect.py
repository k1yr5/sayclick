"""Rectangle filling for GDI frames: clipping, degenerate rects, platform guard."""

from __future__ import annotations

import pytest

from sayclick import screen as screen_module
from sayclick.errors import ScreenUnavailableError

def pixel(rgb: bytearray, width: int, x: int, y: int) -> tuple[int, int, int]:
    offset = (y * width + x) * 3
    return tuple(rgb[offset : offset + 3])  # type: ignore[return-value]

def test_fill_rect_clips_partially_off_screen_rectangles() -> None:
    width, height = 4, 3
    rgb = bytearray(width * height * 3)
    screen_module._fill_rect(rgb, width, height, -2, 1, 2, 2, (255, 0, 0))
    assert [pixel(rgb, width, x, y) for y in range(height) for x in range(width)] == [
        (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0),
        (255, 0, 0), (255, 0, 0), (0, 0, 0), (0, 0, 0),
        (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0),
    ]

    screen_module._fill_rect(rgb, width, height, 1, 0, 10, 10, (0, 255, 0))
    assert pixel(rgb, width, 0, 0) == (0, 0, 0)
    for y in range(height):
        for x in range(1, width):
            assert pixel(rgb, width, x, y) == (0, 255, 0)

def test_fill_rect_ignores_empty_or_fully_offscreen_rectangles() -> None:
    rgb = bytearray([7] * (4 * 3 * 3))
    before = bytes(rgb)
    for rect in [(2, 1, 2, 3), (3, 2, 1, 0), (10, 10, 20, 20), (-5, -5, -1, -1), (0, 0, -1, 3)]:
        screen_module._fill_rect(rgb, 4, 3, *rect, (1, 2, 3))
        assert bytes(rgb) == before

def test_windows_gdi_capture_refuses_to_run_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(screen_module.sys, "platform", "linux")
    with pytest.raises(
        ScreenUnavailableError, match="Windows GDI capture is only available on Windows"
    ):
        screen_module._capture_windows_gdi(max_width=640, jpeg_quality=60)
