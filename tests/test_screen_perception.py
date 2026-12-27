"""Screen encoding, downscaling, synthetic frames, capture fallback, perception."""

from __future__ import annotations

import base64
import struct
import zlib
from array import array

import pytest

import sayclick.screen as screen_module
from sayclick.errors import SchemaError, ScreenUnavailableError
from sayclick.perception import PerceptionAdapter, frame_b64, frame_data_url
from sayclick.screen import (
    PNG_SIGNATURE,
    ScreenFrame,
    capture_screen,
    downscale_rgb,
    encode_png_rgb,
    make_synthetic_frame,
)


def decode_png(data: bytes) -> tuple[int, int, list[bytes], list[tuple[bytes, bytes]]]:
    assert data[:8] == PNG_SIGNATURE
    pos = 8
    chunks: list[bytes] = []
    texts: list[tuple[bytes, bytes]] = []
    idat = b""
    width = height = 0
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        ctype = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])
        assert crc == (zlib.crc32(ctype + body) & 0xFFFFFFFF), f"bad CRC for {ctype!r}"
        chunks.append(ctype)
        if ctype == b"IHDR":
            width, height, depth, color, comp, filt, interlace = struct.unpack(">IIBBBBB", body)
            assert (depth, color, comp, filt, interlace) == (8, 2, 0, 0, 0)
        elif ctype == b"IDAT":
            idat += body
        elif ctype == b"IEND":
            assert body == b""
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * 3 + 1
    assert len(raw) == stride * height
    for y in range(height):
        assert raw[y * stride] == 0  # filter type None
        row = raw[y * stride + 1 : (y + 1) * stride]
        texts.append((b"row", row))
    return width, height, chunks, texts


def test_encode_png_rgb_is_valid_png_with_exact_pixels() -> None:
    rgb = bytes(
        [
            255, 0, 0, 0, 255, 0,
            0, 0, 255, 255, 255, 255,
        ]
    )
    png = encode_png_rgb(2, 2, rgb)
    width, height, chunks, rows = decode_png(png)
    assert (width, height) == (2, 2)
    assert chunks == [b"IHDR", b"IDAT", b"IEND"]
    assert rows[0][1] == rgb[:6]
    assert rows[1][1] == rgb[6:]
    # bytes/bytearray/memoryview inputs are accepted
    assert encode_png_rgb(2, 2, bytearray(rgb)) == png
    assert encode_png_rgb(2, 2, memoryview(rgb)) == png


def test_encode_png_rejects_bad_dimensions() -> None:
    with pytest.raises(ValueError, match="RGB bytes"):
        encode_png_rgb(2, 2, b"\x00" * 11)
    with pytest.raises(ValueError, match="positive"):
        encode_png_rgb(0, 2, b"")
    with pytest.raises(ValueError, match="integers"):
        encode_png_rgb(True, 2, b"\x00" * 6)
    with pytest.raises(ValueError, match="integers"):
        encode_png_rgb(2.5, 2, b"\x00" * 6)  # type: ignore[arg-type]


def test_downscale_rgb_nearest_neighbor() -> None:
    pixels = [
        (0, 0, 0), (10, 0, 0), (20, 0, 0), (30, 0, 0),
        (0, 10, 0), (10, 10, 0), (20, 10, 0), (30, 10, 0),
    ]
    rgb = bytes(channel for pixel in pixels for channel in pixel)
    width, height, small = downscale_rgb(rgb, 4, 2, max_width=2)
    assert (width, height) == (2, 1)
    assert bytes(small) == bytes([0, 0, 0, 20, 0, 0])

    width, height, small = downscale_rgb(rgb, 4, 2, max_width=2)
    assert len(small) == width * height * 3

    # no upscaling when width <= max_width; returns a copy
    width, height, same = downscale_rgb(rgb, 4, 2, max_width=10)
    assert (width, height) == (4, 2)
    assert bytes(same) == rgb


def test_downscale_preserves_aspect_and_minimum_height() -> None:
    rgb = bytes(range(256)) * 20
    width, height, small = downscale_rgb(rgb[: 30 * 20 * 3], 30, 20, max_width=10)
    assert (width, height) == (10, 7)  # round(20 * 10 / 30) = 7
    assert len(small) == 10 * 7 * 3

    # very wide image still has height >= 1
    width, height, _ = downscale_rgb(b"\x00" * (100 * 1 * 3), 100, 1, max_width=10)
    assert (width, height) == (10, 1)


def test_typed_memoryview_pixels_are_processed_as_bytes() -> None:
    pixels = bytes([0, 0, 0, 10, 20, 30, 40, 50, 60, 70, 80, 90])
    words = array("H", [pixels[i] | (pixels[i + 1] << 8) for i in range(0, len(pixels), 2)])
    typed = memoryview(words)
    assert typed.format == "H" and typed.nbytes == len(pixels)

    png = encode_png_rgb(2, 2, typed)
    width, height, _chunks, rows = decode_png(png)
    assert (width, height) == (2, 2)
    assert [row for _kind, row in rows] == [pixels[:6], pixels[6:]]

    # No-upscale path returns a full byte copy, and downscaling addresses bytes.
    width, height, same = downscale_rgb(typed, 2, 2, 2)
    assert (width, height) == (2, 2)
    assert bytes(same) == pixels
    width, height, small = downscale_rgb(typed, 2, 2, 1)
    assert (width, height) == (1, 1)
    assert bytes(small) == bytes([0, 0, 0])


def test_downscale_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="positive"):
        downscale_rgb(b"", 0, 2, 2)
    with pytest.raises(ValueError, match="positive"):
        downscale_rgb(b"", 2, 2, 0)
    with pytest.raises(ValueError, match="does not match"):
        downscale_rgb(b"\x00" * 5, 2, 2, 2)
    with pytest.raises(ValueError, match="must be integers"):
        downscale_rgb(b"\x00" * 3, True, 1, 1)
    with pytest.raises(ValueError, match="must be integers"):
        downscale_rgb(b"\x00" * 6, 2.0, 1, 1)  # type: ignore[arg-type]


def test_synthetic_frame_properties_and_cache() -> None:
    frame = make_synthetic_frame(160, 90)
    assert isinstance(frame, ScreenFrame)
    assert (frame.width, frame.height) == (160, 90)
    assert (frame.original_width, frame.original_height) == (160, 90)
    assert frame.source == "synthetic"
    assert frame.media_type == "image/png"
    assert frame.image_bytes[:8] == PNG_SIGNATURE
    assert frame.captured_at.endswith("Z")
    width, height, chunks, _rows = decode_png(frame.image_bytes)
    assert (width, height) == (160, 90)
    assert chunks == [b"IHDR", b"IDAT", b"IEND"]
    # cache returns the same immutable frame object
    assert make_synthetic_frame(160, 90) is frame
    # default size is deterministic
    default = make_synthetic_frame()
    assert (default.width, default.height) == (960, 540)


@pytest.mark.parametrize("dims", [(0, 10), (10, 0), (-5, 10), (True, 10), (10, 1.5), (9999, 10)])
def test_synthetic_frame_rejects_invalid_dimensions(dims) -> None:
    with pytest.raises(ValueError):
        make_synthetic_frame(*dims)


def test_screen_frame_helpers() -> None:
    frame = ScreenFrame(width=2, height=1, image_bytes=b"hello-bytes", media_type="image/jpeg")
    assert frame.width == 2
    assert frame.b64() == base64.b64encode(b"hello-bytes").decode("ascii")
    assert frame.data_url() == "data:image/jpeg;base64," + frame.b64()
    assert frame_b64(frame) == frame.b64()
    assert frame_data_url(frame) == frame.data_url()


def test_perception_adapter_outputs_model_ready_payload() -> None:
    frame = make_synthetic_frame(160, 90)
    observation = PerceptionAdapter().adapt(frame)
    assert observation.frame is frame
    assert observation.width == 160 and observation.height == 90
    assert base64.b64decode(observation.image_b64) == frame.image_bytes
    assert observation.data_url.startswith("data:image/png;base64,")
    assert observation.image_b64 in observation.data_url
    assert "160x90" in observation.summary
    assert "PNG" in observation.summary
    assert "source=synthetic" in observation.summary
    assert "KB" in observation.summary
    assert "160x90" in PerceptionAdapter.summarize(frame)


def test_perception_adapter_rejects_bad_frames() -> None:
    adapter = PerceptionAdapter()
    with pytest.raises(SchemaError, match="ScreenFrame"):
        adapter.adapt({"width": 1})  # type: ignore[arg-type]
    with pytest.raises(SchemaError, match="invalid dimensions or empty image"):
        adapter.adapt(ScreenFrame(width=10, height=10, image_bytes=b""))
    with pytest.raises(SchemaError, match="empty screen frame"):
        frame_b64(ScreenFrame(width=1, height=1, image_bytes=b""))
    with pytest.raises(SchemaError, match="empty screen frame"):
        frame_data_url(ScreenFrame(width=1, height=1, image_bytes=b""))


def test_screen_frame_input_dimensions_and_downscale_summary() -> None:
    downscaled = ScreenFrame(
        width=1280,
        height=720,
        image_bytes=b"jpeg-bytes",
        media_type="image/jpeg",
        source="pillow",
        original_width=1920,
        original_height=1080,
    )
    assert (downscaled.input_width, downscaled.input_height) == (1920, 1080)
    summary = PerceptionAdapter.summarize(downscaled)
    assert "1280x720 JPEG" in summary
    assert "downscaled from 1920x1080" in summary
    assert "source=pillow" in summary
    observation = PerceptionAdapter().adapt(downscaled)
    assert observation.data_url.startswith("data:image/jpeg;base64,")
    # Frames without original dimensions fall back to their own size.
    plain = ScreenFrame(width=64, height=36, image_bytes=b"x", original_width=0, original_height=0)
    assert (plain.input_width, plain.input_height) == (64, 36)


def test_summary_flags_downscale_when_only_one_original_axis_is_larger() -> None:
    wider_source = ScreenFrame(
        width=640,
        height=480,
        image_bytes=b"abcd",
        media_type="image/png",
        original_width=1280,
        original_height=480,
    )
    summary = PerceptionAdapter.summarize(wider_source)
    assert "640x480 PNG" in summary
    assert "(downscaled from 1280x480" in summary

    same_size = ScreenFrame(
        width=640,
        height=480,
        image_bytes=b"abcd",
        media_type="image/png",
        original_width=640,
        original_height=480,
    )
    same_summary = PerceptionAdapter.summarize(same_size)
    assert "downscaled" not in same_summary
    assert same_summary.startswith("640x480 PNG (")


def test_perception_adapter_rejects_zero_dimension_frame_even_with_image_data() -> None:
    adapter = PerceptionAdapter()
    for width, height in [(0, 10), (10, 0), (-4, 10)]:
        frame = ScreenFrame(width=width, height=height, image_bytes=b"data")
        with pytest.raises(SchemaError, match="invalid dimensions or empty image"):
            adapter.adapt(frame)


def test_capture_screen_tries_backends_in_order_and_falls_back(monkeypatch) -> None:
    good = make_synthetic_frame(64, 36)
    calls: list[str] = []

    def fail_pillow(max_width: int, jpeg_quality: int):
        calls.append("pillow")
        raise RuntimeError("no display server")

    def fail_gdi(max_width: int, jpeg_quality: int):
        calls.append("gdi")
        raise ScreenUnavailableError("BitBlt failed")

    def ok_good(max_width: int, jpeg_quality: int):
        calls.append("good")
        assert max_width == 640 and jpeg_quality == 60
        return good

    monkeypatch.setitem(screen_module._CAPTURE_IMPLS, "pillow", fail_pillow)
    monkeypatch.setitem(screen_module._CAPTURE_IMPLS, "gdi", fail_gdi)
    monkeypatch.setitem(screen_module._CAPTURE_IMPLS, "good", ok_good)

    frame = capture_screen(max_width=640, jpeg_quality=60, backends=("pillow", "gdi", "good"))
    assert frame is good
    assert calls == ["pillow", "gdi", "good"]


def test_capture_screen_reports_all_failures(monkeypatch) -> None:
    def fail(max_width: int, jpeg_quality: int):
        raise RuntimeError("nope")

    monkeypatch.setitem(screen_module._CAPTURE_IMPLS, "pillow", fail)
    with pytest.raises(ScreenUnavailableError) as excinfo:
        capture_screen(backends=("pillow", "unknown"))
    message = str(excinfo.value)
    assert "pillow: RuntimeError: nope" in message
    assert "unknown: unknown capture backend" in message
    assert "Screen capture unavailable" in message

    with pytest.raises(ScreenUnavailableError, match="No screen capture backends"):
        capture_screen(backends=[])

    for bad in (0, -1, True, "640"):
        with pytest.raises(ScreenUnavailableError, match="max_width must be a positive integer"):
            capture_screen(max_width=bad, backends=("pillow",))  # type: ignore[arg-type]


def test_capture_registry_has_expected_backends() -> None:
    assert "pillow" in screen_module._CAPTURE_IMPLS
    assert "gdi" in screen_module._CAPTURE_IMPLS
