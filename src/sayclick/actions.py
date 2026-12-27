"""Action schema, validation, coordinate math, and human descriptions.

Coordinates in model output are always *normalized* in ``[0.0, 1.0]``.
They are converted to integer pixels and validated against the actual frame
dimensions right before execution (or dry-run simulation / replay).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from .errors import ActionValidationError
from .util import contains_surrogate

EXECUTABLE_ACTIONS: tuple[str, ...] = ("move", "click", "scroll", "wait", "type", "key")
PLAN_HINT_ACTIONS: tuple[str, ...] = EXECUTABLE_ACTIONS
FASTPATH_ACTIONS: tuple[str, ...] = ("move", "click", "scroll", "wait", "type", "key", "done")
GEOMETRIC_ACTIONS: frozenset[str] = frozenset({"move", "click", "scroll"})
BUTTONS: tuple[str, ...] = ("left", "right", "middle")
SCROLL_DIRECTIONS: tuple[str, ...] = ("up", "down")

# Frame dimensions are display pixel counts. The cap keeps normalized-coordinate
# math safely inside finite float range while dwarfing any real display.
MAX_FRAME_DIMENSION = 2**31 - 1

MAX_TYPE_CHARS = 2000
MAX_REASON_CHARS = 500
MAX_KEY_CHARS = 64
MIN_WAIT_SECONDS = 0.05
MAX_WAIT_SECONDS = 30.0
MIN_SCROLL_AMOUNT = 1
MAX_SCROLL_AMOUNT = 20
MIN_CLICKS = 1
MAX_CLICKS = 3


@dataclass(frozen=True)
class Action:
    """A validated action. All coordinates are normalized to ``[0, 1]``."""

    kind: str
    x: Optional[float] = None
    y: Optional[float] = None
    button: str = "left"
    clicks: int = 1
    direction: Optional[str] = None
    amount: Optional[int] = None
    seconds: Optional[float] = None
    text: Optional[str] = None
    key: Optional[str] = None
    reason: str = ""
    step_complete: bool = False

    def spec_dict(self) -> dict[str, Any]:
        """The action parameters only (no reasoning metadata)."""

        data: dict[str, Any] = {"action": self.kind}
        if self.kind == "move":
            data.update({"x": self.x, "y": self.y})
        elif self.kind == "click":
            data.update({"x": self.x, "y": self.y, "button": self.button, "clicks": self.clicks})
        elif self.kind == "scroll":
            data.update({"x": self.x, "y": self.y, "direction": self.direction, "amount": self.amount})
        elif self.kind == "wait":
            data["seconds"] = self.seconds
        elif self.kind == "type":
            data["text"] = self.text
        elif self.kind == "key":
            data["key"] = self.key
        return data

    def to_dict(self) -> dict[str, Any]:
        """Action parameters plus non-empty reasoning metadata."""

        data = self.spec_dict()
        if self.reason:
            data["reason"] = self.reason
        if self.step_complete:
            data["step_complete"] = True
        return data


def _is_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        number = float(value)
    except (OverflowError, ValueError):
        # Arbitrarily large JSON integers cannot be converted to a finite float.
        return False
    return math.isfinite(number)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_mapping(data: Any) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise ActionValidationError(f"action must be a JSON object, got {type(data).__name__}")
    return data


def _normalized_coordinate(data: Mapping[str, Any], field: str, kind: str) -> float:
    if field not in data:
        raise ActionValidationError(f"{kind} requires normalized coordinate '{field}'")
    value = data[field]
    if not _is_number(value):
        raise ActionValidationError(f"{kind}.{field} must be a finite number, got {value!r}")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ActionValidationError(
            f"{kind}.{field}={number:g} is outside normalized bounds [0, 1]"
        )
    return number


def _optional_reason(data: Mapping[str, Any], required: bool) -> str:
    if "reason" not in data or data["reason"] is None:
        if required:
            raise ActionValidationError("'reason' is required and must be a short non-empty string")
        return ""
    reason = data["reason"]
    if not isinstance(reason, str):
        raise ActionValidationError("'reason' must be a string")
    if contains_surrogate(reason):
        raise ActionValidationError("'reason' must not contain invalid Unicode surrogate code points")
    reason = " ".join(reason.split())
    if required and not reason:
        raise ActionValidationError("'reason' must not be empty")
    if len(reason) > MAX_REASON_CHARS:
        raise ActionValidationError(f"'reason' must be at most {MAX_REASON_CHARS} characters")
    return reason


def _optional_step_complete(data: Mapping[str, Any]) -> bool:
    if "step_complete" not in data or data["step_complete"] is None:
        return False
    value = data["step_complete"]
    if not isinstance(value, bool):
        raise ActionValidationError("'step_complete' must be true or false")
    return value


def parse_action(
    data: Any,
    *,
    allowed_actions: Sequence[str] = FASTPATH_ACTIONS,
    require_reason: bool = False,
) -> Action:
    """Validate a decoded JSON object and return an :class:`Action`.

    Raises :class:`ActionValidationError` (a ``SchemaError``) with a message
    suitable for feeding back to the model in a repair prompt.
    """

    obj = _require_mapping(data)
    raw_kind = obj.get("action")
    if not isinstance(raw_kind, str) or not raw_kind.strip():
        raise ActionValidationError("'action' is required and must be a non-empty string")
    kind = raw_kind.strip().lower()
    allowed = tuple(allowed_actions)
    if kind not in allowed:
        raise ActionValidationError(f"action must be one of {', '.join(allowed)}; got {kind!r}")

    reason = _optional_reason(obj, required=require_reason)
    step_complete = _optional_step_complete(obj)

    if kind == "done":
        return Action(kind="done", reason=reason, step_complete=False)

    if kind == "move":
        x = _normalized_coordinate(obj, "x", kind)
        y = _normalized_coordinate(obj, "y", kind)
        return Action(kind=kind, x=x, y=y, reason=reason, step_complete=step_complete)

    if kind == "click":
        x = _normalized_coordinate(obj, "x", kind)
        y = _normalized_coordinate(obj, "y", kind)
        raw_button = obj.get("button", "left")
        if not isinstance(raw_button, str):
            raise ActionValidationError("click.button must be one of: left, right, middle")
        button = raw_button.strip().lower()
        if button not in BUTTONS:
            raise ActionValidationError(
                f"click.button must be one of {', '.join(BUTTONS)}; got {raw_button!r}"
            )
        raw_clicks = obj.get("clicks", 1)
        if not _is_int(raw_clicks) or not MIN_CLICKS <= raw_clicks <= MAX_CLICKS:
            raise ActionValidationError(
                f"click.clicks must be an integer from {MIN_CLICKS} to {MAX_CLICKS}; got {raw_clicks!r}"
            )
        return Action(
            kind=kind,
            x=x,
            y=y,
            button=button,
            clicks=raw_clicks,
            reason=reason,
            step_complete=step_complete,
        )

    if kind == "scroll":
        x = _normalized_coordinate(obj, "x", kind)
        y = _normalized_coordinate(obj, "y", kind)
        raw_direction = obj.get("direction")
        if not isinstance(raw_direction, str):
            raise ActionValidationError("scroll.direction is required and must be 'up' or 'down'")
        direction = raw_direction.strip().lower()
        if direction not in SCROLL_DIRECTIONS:
            raise ActionValidationError(
                f"scroll.direction must be 'up' or 'down'; got {raw_direction!r}"
            )
        amount = obj.get("amount")
        if not _is_int(amount) or not MIN_SCROLL_AMOUNT <= amount <= MAX_SCROLL_AMOUNT:
            raise ActionValidationError(
                f"scroll.amount must be an integer from {MIN_SCROLL_AMOUNT} to {MAX_SCROLL_AMOUNT}; got {amount!r}"
            )
        return Action(
            kind=kind,
            x=x,
            y=y,
            direction=direction,
            amount=amount,
            reason=reason,
            step_complete=step_complete,
        )

    if kind == "wait":
        seconds = obj.get("seconds")
        if not _is_number(seconds) or not MIN_WAIT_SECONDS <= float(seconds) <= MAX_WAIT_SECONDS:
            raise ActionValidationError(
                f"wait.seconds must be a number from {MIN_WAIT_SECONDS} to {MAX_WAIT_SECONDS:g}; got {seconds!r}"
            )
        return Action(kind=kind, seconds=float(seconds), reason=reason, step_complete=step_complete)

    if kind == "type":
        text = obj.get("text")
        if not isinstance(text, str) or not text:
            raise ActionValidationError("type.text is required and must be a non-empty string")
        if contains_surrogate(text):
            raise ActionValidationError("type.text must not contain invalid Unicode surrogate code points")
        if len(text) > MAX_TYPE_CHARS:
            raise ActionValidationError(f"type.text must be at most {MAX_TYPE_CHARS} characters")
        return Action(kind=kind, text=text, reason=reason, step_complete=step_complete)

    if kind == "key":
        raw_key = obj.get("key")
        if not isinstance(raw_key, str) or not raw_key.strip():
            raise ActionValidationError("key.key is required and must be a non-empty string")
        if contains_surrogate(raw_key):
            raise ActionValidationError("key.key must not contain invalid Unicode surrogate code points")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_key):
            raise ActionValidationError("key.key must not contain control characters")
        key = raw_key.strip()
        if len(key) > MAX_KEY_CHARS:
            raise ActionValidationError(f"key.key must be at most {MAX_KEY_CHARS} characters")
        return Action(kind=kind, key=key, reason=reason, step_complete=step_complete)

    # Unreachable because ``kind`` was checked against ``allowed`` above.
    raise ActionValidationError(f"unsupported action {kind!r}")


def _positive_dimension(value: Any, name: str) -> int:
    if not _is_int(value) or value <= 0:
        raise ActionValidationError(f"frame {name} must be a positive integer, got {value!r}")
    if value > MAX_FRAME_DIMENSION:
        raise ActionValidationError(
            f"frame {name} is too large (maximum {MAX_FRAME_DIMENSION}), got {value!r}"
        )
    return value


def resolve_pixel(
    action: Action, frame_width: int, frame_height: int
) -> Optional[tuple[int, int]]:
    """Convert normalized coordinates to a validated pixel within the frame.

    Returns ``None`` for actions that do not target a screen position.
    Raises :class:`ActionValidationError` if the resulting pixel would fall
    outside ``[0, width-1] x [0, height-1]``.
    """

    if action.kind not in GEOMETRIC_ACTIONS:
        return None
    width = _positive_dimension(frame_width, "width")
    height = _positive_dimension(frame_height, "height")
    if action.x is None or action.y is None:
        raise ActionValidationError(f"{action.kind} has no coordinates to resolve")
    if not (_is_number(action.x) and _is_number(action.y)):
        raise ActionValidationError(
            f"{action.kind} coordinates ({action.x!r}, {action.y!r}) must be finite numbers"
        )
    if not (0.0 <= action.x <= 1.0 and 0.0 <= action.y <= 1.0):
        raise ActionValidationError(
            f"{action.kind} coordinates ({action.x!r}, {action.y!r}) are outside normalized bounds [0, 1]"
        )
    # Round half up so e.g. 0.5 on a 2px axis maps to pixel 1, not 0
    # (Python's built-in round() uses banker's rounding).
    px = int(math.floor(action.x * (width - 1) + 0.5))
    py = int(math.floor(action.y * (height - 1) + 0.5))
    if not (0 <= px < width and 0 <= py < height):
        raise ActionValidationError(
            f"{action.kind} pixel ({px}, {py}) is outside frame bounds {width}x{height}"
        )
    return px, py


def _fmt_number(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _fmt_seconds(value: float) -> str:
    return _fmt_number(value)


def _shorten(text: str, limit: int = 60) -> str:
    preview = json.dumps(text, ensure_ascii=True)
    if len(preview) <= limit:
        return preview
    if limit <= 0:
        return ""
    suffix = '..."' if limit >= 4 else "..."[:limit]
    # Stop on an escape boundary: an arbitrary slice can leave a dangling
    # backslash or half of a \uXXXX escape, so non-ASCII text near the cut
    # showed up as e.g. "caf\u00...".
    end = limit - len(suffix)
    cut = 0
    while cut < end:
        if preview[cut] == "\\":
            step = 6 if preview.startswith("\\u", cut) else 2
            if cut + step > end:
                break
            cut += step
        else:
            cut += 1
    return preview[:cut] + suffix


def _pixel_suffix(pixel: Optional[tuple[int, int]]) -> str:
    if pixel is None:
        return ""
    return f" -> pixel ({pixel[0]}, {pixel[1]})"


def describe_action(action: Action, pixel: Optional[tuple[int, int]] = None) -> str:
    """Return a compact human-readable description, including pixel target."""

    kind = action.kind
    if kind == "move":
        return f"move pointer to ({_fmt_number(action.x)}, {_fmt_number(action.y)}){_pixel_suffix(pixel)}"
    if kind == "click":
        times = f" x{action.clicks}" if action.clicks > 1 else ""
        return (
            f"click {action.button}{times} at ({_fmt_number(action.x)}, {_fmt_number(action.y)})"
            f"{_pixel_suffix(pixel)}"
        )
    if kind == "scroll":
        return (
            f"scroll {action.direction} {action.amount} at ({_fmt_number(action.x)}, {_fmt_number(action.y)})"
            f"{_pixel_suffix(pixel)}"
        )
    if kind == "wait":
        return f"wait {_fmt_seconds(action.seconds or 0.0)}s"
    if kind == "type":
        return f"type {_shorten(action.text or '')}"
    if kind == "key":
        return f"press {action.key}"
    if kind == "done":
        return "finish (done)"
    return kind
