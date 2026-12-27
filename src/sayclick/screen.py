"""Screen capture, downscaling, and PNG/JPEG frame encoding.

Capture order:
1. Pillow ``ImageGrab`` when Pillow is installed (JPEG output).
2. Pure-stdlib Windows GDI (``BitBlt`` + ``GetDIBits``) producing PNG.
3. Otherwise a clear ``ScreenUnavailableError``.

A deterministic synthetic frame is available for mock runs, dry-run fallback
on headless machines, and tests.
"""

from __future__ import annotations

import base64
import ctypes
import io
import struct
import sys
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Optional, Sequence

from .errors import ScreenUnavailableError
from .util import utc_now_iso

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SYNTHETIC_WIDTH = 960
SYNTHETIC_HEIGHT = 540


@dataclass(frozen=True)
class ScreenFrame:
    """A single downscaled screen image plus its metadata."""

    width: int
    height: int
    image_bytes: bytes
    media_type: str = "image/jpeg"
    source: str = "capture"
    original_width: int = 0
    original_height: int = 0
    captured_at: str = field(default_factory=utc_now_iso)

    def b64(self) -> str:
        return base64.b64encode(self.image_bytes).decode("ascii")

    def data_url(self) -> str:
        return f"data:{self.media_type};base64,{self.b64()}"

    @property
    def input_width(self) -> int:
        """Coordinate space width for actions: original display width if known."""

        return self.original_width if self.original_width > 0 else self.width

    @property
    def input_height(self) -> int:
        """Coordinate space height for actions: original display height if known."""

        return self.original_height if self.original_height > 0 else self.height


# ---------------------------------------------------------------------------
# Pure-stdlib image primitives
# ---------------------------------------------------------------------------


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(chunk_type)
    checksum = zlib.crc32(data, checksum) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", checksum)


def encode_png_rgb(width: int, height: int, rgb: bytes | bytearray | memoryview) -> bytes:
    """Encode packed 8-bit RGB pixels as a PNG using only the stdlib."""

    if isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int):
        raise ValueError("PNG dimensions must be integers")
    if width <= 0 or height <= 0:
        raise ValueError("PNG dimensions must be positive")
    view = memoryview(rgb)
    if view.format != "B" or view.ndim != 1 or not view.c_contiguous:
        view = memoryview(view.tobytes())
    if view.nbytes != width * height * 3:
        raise ValueError(f"expected {width * height * 3} RGB bytes, got {view.nbytes}")
    row_bytes = width * 3
    # One filter byte (0 = None) per scanline, followed by the row pixels.
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        start = y * row_bytes
        raw.extend(view[start : start + row_bytes])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 6)
    return PNG_SIGNATURE + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def downscale_rgb(
    rgb: bytes | bytearray | memoryview, width: int, height: int, max_width: int
) -> tuple[int, int, bytearray]:
    """Nearest-neighbor downscale so width <= ``max_width`` (aspect preserved)."""

    if any(isinstance(value, bool) or not isinstance(value, int) for value in (width, height, max_width)):
        raise ValueError("dimensions and max_width must be integers")
    if width <= 0 or height <= 0 or max_width <= 0:
        raise ValueError("dimensions and max_width must be positive")
    view = memoryview(rgb)
    if view.format != "B" or view.ndim != 1 or not view.c_contiguous:
        view = memoryview(view.tobytes())
    if view.nbytes != width * height * 3:
        raise ValueError("RGB buffer size does not match dimensions")
    if width <= max_width:
        return width, height, bytearray(view)
    target_w = max_width
    target_h = max(1, int(round(height * target_w / width)))
    source = bytes(view) if not isinstance(view, (bytes, bytearray)) else view
    out = bytearray(target_w * target_h * 3)
    x_offsets = [(tx * width // target_w) * 3 for tx in range(target_w)]
    for ty in range(target_h):
        sy = min(height - 1, ty * height // target_h)
        row_base = sy * width * 3
        out_base = ty * target_w * 3
        for tx, xoff in enumerate(x_offsets):
            src_index = row_base + xoff
            dst_index = out_base + tx * 3
            out[dst_index : dst_index + 3] = source[src_index : src_index + 3]
    return target_w, target_h, out


def _frame_from_rgb(
    rgb: bytes | bytearray,
    width: int,
    height: int,
    max_width: int,
    *,
    source: str,
) -> ScreenFrame:
    target_w, target_h, small = downscale_rgb(rgb, width, height, max_width)
    png = encode_png_rgb(target_w, target_h, small)
    return ScreenFrame(
        width=target_w,
        height=target_h,
        image_bytes=png,
        media_type="image/png",
        source=source,
        original_width=width,
        original_height=height,
    )


def _fill_rect(
    rgb: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int],
) -> None:
    left = max(0, min(width, x0))
    right = max(0, min(width, x1))
    top = max(0, min(height, y0))
    bottom = max(0, min(height, y1))
    if right <= left or bottom <= top:
        return
    span = bytes(color) * (right - left)
    for y in range(top, bottom):
        start = (y * width + left) * 3
        rgb[start : start + len(span)] = span


@lru_cache(maxsize=6)
def make_synthetic_frame(width: int = SYNTHETIC_WIDTH, height: int = SYNTHETIC_HEIGHT) -> ScreenFrame:
    """Generate a deterministic desktop-like frame without touching the screen.

    Used by the mock backend (which never captures or executes), as a dry-run
    fallback on headless machines, and in tests.
    """

    if isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int):
        raise ValueError("synthetic frame dimensions must be integers")
    if not (1 <= width <= 7680 and 1 <= height <= 7680):
        raise ValueError("synthetic frame dimensions are out of range")

    top_h = max(1, height // 14)
    side_w = max(1, width // 6)
    rgb = bytearray(width * height * 3)
    top_color = bytes((22, 26, 36))
    side_color = (28, 34, 50)

    for y in range(height):
        row_start = y * width * 3
        if y < top_h:
            rgb[row_start : row_start + width * 3] = top_color * width
            continue
        t = (y - top_h) / max(1, height - top_h - 1)
        base_r = int(16 + 16 * t)
        base_g = int(24 + 22 * t)
        base_b = int(42 + 34 * t)
        row = bytearray(bytes(side_color) * side_w)
        span = max(1, width - side_w - 1)
        for x in range(side_w, width):
            u = (x - side_w) / span
            row.extend(
                (
                    min(255, int(base_r + 20 * u)),
                    min(255, int(base_g + 24 * u)),
                    min(255, int(base_b + 34 * u)),
                )
            )
        rgb[row_start : row_start + width * 3] = row

    # Top bar accent.
    _fill_rect(
        rgb,
        width,
        height,
        int(width * 0.03),
        max(1, top_h // 3),
        int(width * 0.12),
        max(2, top_h - top_h // 3),
        (88, 166, 255),
    )
    # Sidebar "nav" items.
    for i in range(5):
        y0 = top_h + int(height * 0.06) + i * max(6, height // 12)
        _fill_rect(
            rgb,
            width,
            height,
            max(2, width // 36),
            y0,
            max(4, side_w - width // 36),
            y0 + max(3, height // 40),
            (52, 63, 88) if i else (88, 166, 255),
        )
    # Three stacked "result cards" on the right; the first is the demo folder.
    margin = max(4, int(width * 0.04))
    gap = max(4, int(height * 0.035))
    x0 = side_w + margin
    x1 = width - margin
    available = height - top_h - 2 * margin
    card_h = max(6, (available - 2 * gap) // 3)
    cards = (
        ((46, 62, 94), 0.62, (255, 196, 92)),
        ((38, 52, 78), 0.78, (120, 200, 160)),
        ((52, 66, 100), 0.54, (150, 165, 200)),
    )
    for index, (color, width_factor, accent) in enumerate(cards):
        y0 = top_h + margin + index * (card_h + gap)
        y1 = y0 + card_h
        cx1 = x0 + max(8, int((x1 - x0) * width_factor))
        _fill_rect(rgb, width, height, x0, y0, cx1, y1, color)
        _fill_rect(
            rgb,
            width,
            height,
            x0 + max(2, width // 100),
            y0 + max(2, card_h // 4),
            x0 + max(6, width // 30),
            y1 - max(2, card_h // 4),
            accent,
        )

    frame = _frame_from_rgb(rgb, width, height, max_width=width, source="synthetic")
    return frame


# ---------------------------------------------------------------------------
# Real capture implementations
# ---------------------------------------------------------------------------


def _capture_pillow(max_width: int, jpeg_quality: int) -> ScreenFrame:
    try:
        from PIL import Image, ImageGrab
    except Exception as exc:  # pragma: no cover - depends on optional extra
        raise ScreenUnavailableError(f"Pillow is not available ({exc})") from exc
    try:
        shot = ImageGrab.grab()
    except Exception as exc:
        raise ScreenUnavailableError(f"ImageGrab.grab() failed: {type(exc).__name__}: {exc}") from exc
    original_width, original_height = shot.size
    if original_width <= 0 or original_height <= 0:
        raise ScreenUnavailableError("screen capture returned an empty image")
    image = shot.convert("RGB")
    if original_width > max_width:
        target_w = max_width
        target_h = max(1, int(round(original_height * target_w / original_width)))
        resampling = getattr(Image, "Resampling", Image)
        image = image.resize((target_w, target_h), resampling.LANCZOS)
    buffer = io.BytesIO()
    try:
        image.save(buffer, format="JPEG", quality=int(jpeg_quality), optimize=False)
    except Exception as exc:
        raise ScreenUnavailableError(f"JPEG encoding failed: {type(exc).__name__}: {exc}") from exc
    return ScreenFrame(
        width=image.width,
        height=image.height,
        image_bytes=buffer.getvalue(),
        media_type="image/jpeg",
        source="pillow",
        original_width=original_width,
        original_height=original_height,
    )


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("bmiHeader", _BitmapInfoHeader), ("bmiColors", ctypes.c_uint32 * 3)]


def _capture_windows_gdi(max_width: int, jpeg_quality: int) -> ScreenFrame:
    """Capture the primary display with GDI; no third-party packages needed."""

    if sys.platform != "win32":
        raise ScreenUnavailableError("Windows GDI capture is only available on Windows")
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL

    width = int(user32.GetSystemMetrics(0))
    height = int(user32.GetSystemMetrics(1))
    if width <= 0 or height <= 0:
        raise ScreenUnavailableError("no interactive desktop / primary monitor reported")

    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise ScreenUnavailableError(f"GetDC failed (winerror {ctypes.get_last_error()})")
    mem_dc = None
    bitmap = None
    old_bitmap = None
    try:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        if not mem_dc:
            raise ScreenUnavailableError(f"CreateCompatibleDC failed (winerror {ctypes.get_last_error()})")
        bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
        if not bitmap:
            raise ScreenUnavailableError(f"CreateCompatibleBitmap failed (winerror {ctypes.get_last_error()})")
        old_bitmap = gdi32.SelectObject(mem_dc, bitmap)
        src_copy = 0x00CC0020
        capture_blt = 0x40000000
        if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, 0, 0, src_copy | capture_blt):
            raise ScreenUnavailableError(f"BitBlt failed (winerror {ctypes.get_last_error()})")

        bmi = _BitmapInfo()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BitmapInfoHeader)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down rows
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB
        buffer_size = width * height * 4
        bits = ctypes.create_string_buffer(buffer_size)
        lines = gdi32.GetDIBits(mem_dc, bitmap, 0, height, bits, ctypes.byref(bmi), 0)
        if lines != height:
            raise ScreenUnavailableError(f"GetDIBits copied {lines} of {height} scanlines")
    finally:
        if mem_dc and old_bitmap:
            gdi32.SelectObject(mem_dc, old_bitmap)
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        if screen_dc:
            user32.ReleaseDC(None, screen_dc)

    raw = bits.raw  # BGRA, top-down
    rgb = bytearray(width * height * 3)
    rgb[0::3] = raw[2::4]
    rgb[1::3] = raw[1::4]
    rgb[2::3] = raw[0::4]
    return _frame_from_rgb(rgb, width, height, max_width, source="win32-gdi")


_CAPTURE_IMPLS: dict[str, Callable[[int, int], ScreenFrame]] = {
    "pillow": _capture_pillow,
    "gdi": _capture_windows_gdi,
}


def capture_screen(
    max_width: int = 1280,
    jpeg_quality: int = 70,
    *,
    backends: Optional[Sequence[str]] = None,
) -> ScreenFrame:
    """Capture, downscale, and encode the current screen.

    ``backends`` optionally restricts/orders the capture implementations
    (used for diagnostics and tests); the default tries Pillow, then GDI on
    Windows.
    """

    if isinstance(max_width, bool) or not isinstance(max_width, int) or max_width <= 0:
        raise ScreenUnavailableError("max_width must be a positive integer")
    if isinstance(jpeg_quality, bool) or not isinstance(jpeg_quality, int) or not (1 <= jpeg_quality <= 100):
        raise ScreenUnavailableError("jpeg_quality must be an integer between 1 and 100")
    if backends is None:
        candidates = ["pillow"] + (["gdi"] if sys.platform == "win32" else [])
    else:
        candidates = list(backends)
    if not candidates:
        raise ScreenUnavailableError(
            "No screen capture backends are available. Use --mock for an offline demo "
            "or --dry-run to fall back to a synthetic frame."
        )

    failures: list[str] = []
    for name in candidates:
        impl = _CAPTURE_IMPLS.get(name)
        if impl is None:
            failures.append(f"{name}: unknown capture backend")
            continue
        try:
            return impl(max_width, jpeg_quality)
        except ScreenUnavailableError as exc:
            failures.append(f"{name}: {exc}")
        except Exception as exc:  # defensive: third-party capture can raise anything
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
    raise ScreenUnavailableError(
        "Screen capture unavailable (" + "; ".join(failures) + "). "
        "Use --mock for an offline demo or --dry-run to fall back to a synthetic frame."
    )
