"""Pillow capture error paths: grab failure, empty image, JPEG encode failure."""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from sayclick import screen as screen_module
from sayclick.errors import ScreenUnavailableError

def fake_pil(*, grab: Any, image: Any = None) -> types.ModuleType:
    module = types.ModuleType("PIL")
    module.Image = image if image is not None else types.SimpleNamespace()
    module.ImageGrab = types.SimpleNamespace(grab=grab)
    return module

def test_pillow_grab_failure_names_the_underlying_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def grab() -> Any:
        raise RuntimeError("no display available")

    monkeypatch.setitem(sys.modules, "PIL", fake_pil(grab=grab))
    with pytest.raises(
        ScreenUnavailableError, match=r"^ImageGrab\.grab\(\) failed: RuntimeError: no display available$"
    ):
        screen_module._capture_pillow(max_width=640, jpeg_quality=60)

def test_pillow_empty_image_is_reported_before_encoding(monkeypatch: pytest.MonkeyPatch) -> None:
    shot = types.SimpleNamespace(size=(0, 0))

    class NoConvert:
        def convert(self, mode: str) -> Any:  # pragma: no cover - must not be reached
            raise AssertionError("empty capture must not be converted")

    shot.convert = NoConvert().convert
    monkeypatch.setitem(sys.modules, "PIL", fake_pil(grab=lambda: shot))
    with pytest.raises(ScreenUnavailableError, match=r"^screen capture returned an empty image$"):
        screen_module._capture_pillow(max_width=640, jpeg_quality=60)

def test_pillow_jpeg_encode_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenImage:
        width = 64
        height = 48

        def save(self, buffer: Any, **kwargs: Any) -> None:
            raise ValueError("cannot write JPEG")

    shot = types.SimpleNamespace(size=(64, 48), convert=lambda mode: BrokenImage())
    monkeypatch.setitem(sys.modules, "PIL", fake_pil(grab=lambda: shot))
    with pytest.raises(
        ScreenUnavailableError, match=r"^JPEG encoding failed: ValueError: cannot write JPEG$"
    ):
        screen_module._capture_pillow(max_width=640, jpeg_quality=60)


@pytest.mark.parametrize("quality", [0, -1, 101, True, 70.5, "70"])
def test_capture_screen_rejects_invalid_jpeg_quality_before_any_backend(quality: Any) -> None:
    with pytest.raises(ScreenUnavailableError, match=r"^jpeg_quality must be an integer between 1 and 100$"):
        screen_module.capture_screen(max_width=640, jpeg_quality=quality, backends=[])  # type: ignore[arg-type]
