"""Windows GDI capture: BGRA-to-RGB conversion, native cleanup, and failure paths."""

from __future__ import annotations

import ctypes
from types import SimpleNamespace

import pytest

from sayclick import screen as screen_module
from sayclick.errors import ScreenUnavailableError
from sayclick.screen import _capture_windows_gdi, encode_png_rgb


def _install_fake_gdi(
    monkeypatch: pytest.MonkeyPatch,
    *,
    width: int = 2,
    height: int = 2,
    getdc: int = 101,
    memdc: int = 202,
    bitmap: int = 303,
    bitblt: int = 1,
    lines: int | None = None,
    bgra: bytes | None = None,
) -> list[tuple[str, tuple]]:
    """Replace WinDLL with deterministic GDI stubs that record every call."""

    calls: list[tuple[str, tuple]] = []

    def stub(name: str, impl):
        def fn(*args):
            calls.append((name, args))
            return impl(*args)

        fn.argtypes = None
        fn.restype = None
        return fn

    def get_dibits(mem_dc, bitmap, start, count, bits, bmi, flags):
        pixel_bytes = bgra or bytes(count * width * 4)
        ctypes.memmove(bits, pixel_bytes, len(pixel_bytes))
        return count if lines is None else lines

    def fake_win_dll(name: str, **kwargs):
        if name == "user32":
            return SimpleNamespace(**{
                "GetSystemMetrics": stub("GetSystemMetrics", lambda index: width if index == 0 else height),
                "GetDC": stub("GetDC", lambda hwnd: getdc),
                "ReleaseDC": stub("ReleaseDC", lambda hwnd, dc: 1),
            })
        assert name == "gdi32"
        return SimpleNamespace(**{
            "CreateCompatibleDC": stub("CreateCompatibleDC", lambda dc: memdc),
            "CreateCompatibleBitmap": stub("CreateCompatibleBitmap", lambda dc, w, h: bitmap),
            "SelectObject": stub("SelectObject", lambda dc, obj: 1),
            "BitBlt": stub("BitBlt", lambda *args: bitblt),
            "GetDIBits": stub("GetDIBits", get_dibits),
            "DeleteObject": stub("DeleteObject", lambda obj: 1),
            "DeleteDC": stub("DeleteDC", lambda dc: 1),
        })

    monkeypatch.setattr(screen_module.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", fake_win_dll, raising=False)
    return calls


def test_gdi_capture_converts_bgra_to_rgb_png_and_releases_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bgra = bytes([
        10, 20, 30, 255,
        40, 50, 60, 255,
        70, 80, 90, 255,
        100, 110, 120, 255,
    ])
    calls = _install_fake_gdi(monkeypatch, bgra=bgra)
    frame = _capture_windows_gdi(2, 70)

    assert frame.source == "win32-gdi"
    assert frame.media_type == "image/png"
    assert (frame.width, frame.height) == (2, 2)
    assert (frame.original_width, frame.original_height) == (2, 2)
    expected_rgb = bytes([
        30, 20, 10,
        60, 50, 40,
        90, 80, 70,
        120, 110, 100,
    ])
    assert frame.image_bytes == encode_png_rgb(2, 2, expected_rgb)
    assert [name for name, _ in calls] == [
        "GetSystemMetrics",
        "GetSystemMetrics",
        "GetDC",
        "CreateCompatibleDC",
        "CreateCompatibleBitmap",
        "SelectObject",
        "BitBlt",
        "GetDIBits",
        "SelectObject",
        "DeleteObject",
        "DeleteDC",
        "ReleaseDC",
    ]
    assert calls[-1] == ("ReleaseDC", (None, 101))


def test_gdi_capture_stops_immediately_when_getdc_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install_fake_gdi(monkeypatch, getdc=0)
    with pytest.raises(ScreenUnavailableError, match="GetDC failed"):
        _capture_windows_gdi(2, 70)
    assert [name for name, _ in calls] == ["GetSystemMetrics", "GetSystemMetrics", "GetDC"]


def test_gdi_capture_releases_native_resources_when_bitblt_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_fake_gdi(monkeypatch, bitblt=0)
    with pytest.raises(ScreenUnavailableError, match="BitBlt failed"):
        _capture_windows_gdi(2, 70)
    assert [name for name, _ in calls] == [
        "GetSystemMetrics",
        "GetSystemMetrics",
        "GetDC",
        "CreateCompatibleDC",
        "CreateCompatibleBitmap",
        "SelectObject",
        "BitBlt",
        "SelectObject",
        "DeleteObject",
        "DeleteDC",
        "ReleaseDC",
    ]


def test_gdi_capture_rejects_partial_scanline_copy_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_fake_gdi(monkeypatch, lines=1)
    with pytest.raises(ScreenUnavailableError, match="GetDIBits copied 1 of 2 scanlines"):
        _capture_windows_gdi(2, 70)
    assert [name for name, _ in calls][-4:] == [
        "SelectObject",
        "DeleteObject",
        "DeleteDC",
        "ReleaseDC",
    ]


@pytest.mark.parametrize(("width", "height"), [(0, 2), (2, 0), (-1, 2)])
def test_gdi_capture_rejects_non_positive_monitor_before_getdc(
    monkeypatch: pytest.MonkeyPatch, width: int, height: int
) -> None:
    calls = _install_fake_gdi(monkeypatch, width=width, height=height)
    with pytest.raises(ScreenUnavailableError, match="no interactive desktop / primary monitor reported"):
        _capture_windows_gdi(2, 70)
    assert [name for name, _ in calls] == ["GetSystemMetrics", "GetSystemMetrics"]


def test_gdi_capture_releases_dc_when_compatible_dc_creation_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_fake_gdi(monkeypatch, memdc=0)
    with pytest.raises(ScreenUnavailableError, match="CreateCompatibleDC failed"):
        _capture_windows_gdi(2, 70)
    assert [name for name, _ in calls] == [
        "GetSystemMetrics",
        "GetSystemMetrics",
        "GetDC",
        "CreateCompatibleDC",
        "ReleaseDC",
    ]


def test_gdi_capture_releases_dc_when_bitmap_creation_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_fake_gdi(monkeypatch, bitmap=0)
    with pytest.raises(ScreenUnavailableError, match="CreateCompatibleBitmap failed"):
        _capture_windows_gdi(2, 70)
    assert [name for name, _ in calls] == [
        "GetSystemMetrics",
        "GetSystemMetrics",
        "GetDC",
        "CreateCompatibleDC",
        "CreateCompatibleBitmap",
        "DeleteDC",
        "ReleaseDC",
    ]
