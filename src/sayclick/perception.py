"""Perception adapter: turns a captured frame into model-ready inputs."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

from .errors import SchemaError
from .screen import ScreenFrame


@dataclass(frozen=True)
class Observation:
    """A frame prepared for the vision-capable model backends."""

    frame: ScreenFrame
    image_b64: str
    data_url: str
    summary: str

    @property
    def width(self) -> int:
        return self.frame.width

    @property
    def height(self) -> int:
        return self.frame.height


class PerceptionAdapter:
    """Encodes frames once and provides a compact textual summary."""

    def adapt(self, frame: ScreenFrame) -> Observation:
        if not isinstance(frame, ScreenFrame):
            raise SchemaError("PerceptionAdapter.adapt expects a ScreenFrame")
        if frame.width <= 0 or frame.height <= 0 or not frame.image_bytes:
            raise SchemaError("ScreenFrame has invalid dimensions or empty image data")
        image_b64 = base64.b64encode(frame.image_bytes).decode("ascii")
        data_url = f"data:{frame.media_type};base64,{image_b64}"
        summary = self.summarize(frame)
        return Observation(frame=frame, image_b64=image_b64, data_url=data_url, summary=summary)

    @staticmethod
    def summarize(frame: ScreenFrame) -> str:
        media = frame.media_type.replace("image/", "").upper()
        kilobytes = len(frame.image_bytes) / 1024.0
        if frame.original_width > frame.width or frame.original_height > frame.height:
            return (
                f"{frame.width}x{frame.height} {media} (downscaled from "
                f"{frame.original_width}x{frame.original_height}, {kilobytes:.1f} KB, "
                f"source={frame.source})"
            )
        return f"{frame.width}x{frame.height} {media} ({kilobytes:.1f} KB, source={frame.source})"


def frame_b64(frame: ScreenFrame) -> str:
    """Base64 payload for a frame (raises ``SchemaError`` on invalid data)."""

    if not frame.image_bytes:
        raise SchemaError("cannot encode an empty screen frame")
    try:
        return base64.b64encode(frame.image_bytes).decode("ascii")
    except (binascii.Error, ValueError) as exc:  # pragma: no cover - defensive
        raise SchemaError(f"could not base64-encode frame: {exc}") from exc


def frame_data_url(frame: ScreenFrame) -> str:
    return f"data:{frame.media_type};base64,{frame_b64(frame)}"
