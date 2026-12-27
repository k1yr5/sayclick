"""JSONL trace writing, loading, validation, and deterministic replay."""

from __future__ import annotations

import json
import math
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from .actions import (
    EXECUTABLE_ACTIONS,
    MAX_FRAME_DIMENSION,
    Action,
    describe_action,
    parse_action,
    resolve_pixel,
)
from .errors import ActionValidationError, SchemaError, TraceError
from .util import utc_now_iso

TRACE_VERSION = 1
REPLAYABLE_STATUSES = ("dry_run", "executed")


def _positive_int(value: Any, label: str, path: Path, line: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise TraceError(f"{path}:{line}: {label} must be a positive integer, got {value!r}")
    if value > MAX_FRAME_DIMENSION:
        raise TraceError(
            f"{path}:{line}: {label} is too large (maximum {MAX_FRAME_DIMENSION}), got {value!r}"
        )
    return value


def _non_finite_in(value: Any) -> Optional[float]:
    """Return the first NaN/Infinity found in a JSON-like value, if any."""

    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, float):
            if not math.isfinite(item):
                return item
        elif isinstance(item, Mapping):
            pending.extend(item.values())
        elif isinstance(item, (list, tuple)):
            pending.extend(item)
    return None


def _extract_frame_dims(frame: Any, path: Path, line: int, label: str) -> tuple[int, int]:
    if not isinstance(frame, Mapping):
        raise TraceError(f"{path}:{line}: {label} must be an object with width and height")
    width = _positive_int(frame.get("width"), f"{label}.width", path, line)
    height = _positive_int(frame.get("height"), f"{label}.height", path, line)
    return width, height


class TraceWriter:
    """Incremental JSONL writer. Every event is flushed immediately."""

    def __init__(self, path: str | Path, *, clock=utc_now_iso) -> None:
        self.path = Path(path)
        self._clock = clock
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = self.path.open(
                "w", encoding="utf-8", errors="backslashreplace", newline="\n"
            )
        except (OSError, UnicodeError) as exc:
            raise TraceError(f"Could not open trace file {self.path}: {exc}") from exc
        self._closed = False

    def write(self, event: str | Mapping[str, Any], **fields: Any) -> dict[str, Any]:
        """Write one event. Accepts ``write("plan", ...)`` or ``write({...})``."""

        if self._closed:
            raise TraceError("Trace writer is closed")
        if isinstance(event, str):
            record: dict[str, Any] = {"type": event}
        elif isinstance(event, Mapping):
            record = dict(event)
        else:
            raise TraceError("Trace event must be a type string or a mapping")
        record.update(fields)
        event_type = record.get("type")
        if not isinstance(event_type, str) or not event_type:
            raise TraceError("Trace event is missing a non-empty 'type'")
        record.setdefault("ts", self._clock())
        try:
            line = json.dumps(record, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise TraceError(f"Could not serialize trace event {event_type!r}: {exc}") from exc
        try:
            self._fh.write(line + "\n")
            self._fh.flush()
        except OSError as exc:
            raise TraceError(f"Could not write trace file {self.path}: {exc}") from exc
        return record

    def close(self) -> None:
        if not self._closed:
            try:
                self._fh.close()
            except OSError:  # pragma: no cover - defensive
                pass
            self._closed = True

    def __enter__(self) -> "TraceWriter":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


def default_trace_path(trace_dir: str | Path, *, now: Optional[datetime] = None) -> Path:
    """Create ``trace_dir`` if needed and return a unique trace filename."""

    directory = Path(trace_dir)
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise TraceError(f"Could not create trace directory {directory}: {exc}") from exc
    moment = now or datetime.now(timezone.utc)
    stamp = moment.strftime("%Y%m%d-%H%M%S")
    for _ in range(8):
        candidate = directory / f"run-{stamp}-{secrets.token_hex(3)}.jsonl"
        if not candidate.exists():
            return candidate
    raise TraceError(f"Could not allocate a unique trace file in {directory}")


@dataclass(frozen=True)
class RecordedAction:
    line: int
    step_index: Optional[int]
    finalizing: bool
    action: Action
    status: str
    pixels: Optional[tuple[int, int]]
    detail: str
    frame_width: int
    frame_height: int


@dataclass(frozen=True)
class Trace:
    path: Path
    run_start: dict[str, Any]
    plan: Optional[dict[str, Any]]
    actions: tuple[RecordedAction, ...]
    finish: Optional[dict[str, Any]]
    events: tuple[dict[str, Any], ...]

    @property
    def goal(self) -> str:
        goal = self.run_start.get("goal")
        return goal if isinstance(goal, str) else ""

    @property
    def backend(self) -> str:
        backend = self.run_start.get("backend")
        return backend if isinstance(backend, str) else ""

    @property
    def dry_run(self) -> bool:
        return bool(self.run_start.get("dry_run", False))

    @property
    def status(self) -> str:
        if self.finish is None:
            return "incomplete"
        status = self.finish.get("status")
        return status if isinstance(status, str) else "unknown"


@dataclass(frozen=True)
class ReplayStep:
    index: int
    recorded: RecordedAction
    pixels: Optional[tuple[int, int]]
    would: Optional[str]
    skipped_reason: Optional[str]

    @property
    def step_label(self) -> str:
        if self.recorded.step_index is not None:
            return f"step {self.recorded.step_index + 1}"
        return "final check"


@dataclass(frozen=True)
class ReplayResult:
    trace: Trace
    steps: tuple[ReplayStep, ...]
    replayed_count: int
    skipped_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace": str(self.trace.path),
            "goal": self.trace.goal,
            "backend": self.trace.backend,
            "dry_run": self.trace.dry_run,
            "recorded_status": self.trace.status,
            "plan": self.trace.plan,
            "replayed_count": self.replayed_count,
            "skipped_count": self.skipped_count,
            "steps": [
                {
                    "index": step.index,
                    "step": step.step_label,
                    "action": step.recorded.action.to_dict(),
                    "recorded_status": step.recorded.status,
                    "frame": {
                        "width": step.recorded.frame_width,
                        "height": step.recorded.frame_height,
                    },
                    "pixels": list(step.pixels) if step.pixels is not None else None,
                    "would": step.would,
                    "skipped_reason": step.skipped_reason,
                }
                for step in self.steps
            ],
        }


def read_trace_events(path: str | Path) -> list[tuple[int, dict[str, Any]]]:
    """Read raw ``(line_number, event)`` pairs, skipping blank lines."""

    trace_path = Path(path)
    if not trace_path.exists():
        raise TraceError(f"Trace file not found: {trace_path}")
    if not trace_path.is_file():
        raise TraceError(f"Trace path is not a file: {trace_path}")
    try:
        content = trace_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise TraceError(f"Could not read trace file {trace_path}: {exc}") from exc
    # Split on real line breaks only. str.splitlines() also breaks on U+2028,
    # U+2029, U+0085 and friends, which are legal unescaped inside JSON strings
    # and are written raw by TraceWriter (ensure_ascii=False), so a recorded
    # action text or goal containing one made the trace unreadable.
    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    events: list[tuple[int, dict[str, Any]]] = []
    for line_no, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text:
            continue
        if text.count("{") + text.count("[") > 512:
            depth = 0
            in_str = False
            esc = False
            for ch in text:
                if esc:
                    esc = False
                elif ch == "\\" and in_str:
                    esc = True
                elif ch == '"':
                    in_str = not in_str
                elif not in_str:
                    if ch in "{[":
                        depth += 1
                        if depth > 256:
                            raise TraceError(
                                f"{trace_path}:{line_no}: invalid JSON: nesting is too deep"
                            )
                    elif ch in "}]" and depth > 0:
                        depth -= 1
        try:
            decoded = json.loads(text)
        except RecursionError as exc:
            raise TraceError(
                f"{trace_path}:{line_no}: invalid JSON: nesting is too deep"
            ) from exc
        except ValueError as exc:
            detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
            raise TraceError(f"{trace_path}:{line_no}: invalid JSON: {detail}") from exc
        if not isinstance(decoded, dict):
            raise TraceError(
                f"{trace_path}:{line_no}: expected a JSON object, got {type(decoded).__name__}"
            )
        event_type = decoded.get("type")
        if not isinstance(event_type, str) or not event_type:
            raise TraceError(f"{trace_path}:{line_no}: event is missing a non-empty 'type'")
        events.append((line_no, decoded))
    return events


def load_trace(path: str | Path) -> Trace:
    """Parse and validate a trace file, including recorded action bounds."""

    trace_path = Path(path)
    pairs = read_trace_events(trace_path)
    if not pairs:
        raise TraceError(f"{trace_path}: trace is empty")

    first_line, first = pairs[0]
    if first.get("type") != "run_start":
        raise TraceError(
            f"{trace_path}:{first_line}: first event must be 'run_start', got {first.get('type')!r}"
        )
    run_start = first
    run_frame: Optional[tuple[int, int]] = None
    if "frame" in run_start and run_start["frame"] is not None:
        run_frame = _extract_frame_dims(run_start["frame"], trace_path, first_line, "frame")

    plan: Optional[dict[str, Any]] = None
    finish: Optional[dict[str, Any]] = None
    actions: list[RecordedAction] = []

    for line_no, event in pairs[1:]:
        event_type = event.get("type")
        if event_type == "plan" and plan is None:
            plan = event
            continue
        if event_type == "finish" and finish is None:
            finish = event
            continue
        if event_type != "action":
            continue

        raw_action = event.get("action")
        if not isinstance(raw_action, Mapping):
            raise TraceError(f"{trace_path}:{line_no}: action event is missing an 'action' object")
        try:
            action = parse_action(
                raw_action, allowed_actions=EXECUTABLE_ACTIONS, require_reason=False
            )
        except SchemaError as exc:
            raise TraceError(f"{trace_path}:{line_no}: invalid recorded action: {exc}") from exc

        if "frame" in event and event["frame"] is not None:
            frame_width, frame_height = _extract_frame_dims(
                event["frame"], trace_path, line_no, "frame"
            )
        elif run_frame is not None:
            frame_width, frame_height = run_frame
        else:
            raise TraceError(
                f"{trace_path}:{line_no}: action event has no frame dimensions and run_start has no frame"
            )

        try:
            pixels = resolve_pixel(action, frame_width, frame_height)
        except ActionValidationError as exc:
            raise TraceError(f"{trace_path}:{line_no}: recorded action is out of bounds: {exc}") from exc

        raw_step = event.get("step_index")
        if raw_step is not None and (
            isinstance(raw_step, bool) or not isinstance(raw_step, int) or raw_step < 0
        ):
            raise TraceError(
                f"{trace_path}:{line_no}: step_index must be an integer or null; negative values are not valid"
            )
        raw_status = event.get("status")
        status = raw_status if isinstance(raw_status, str) and raw_status else "unknown"
        detail = event.get("detail")
        actions.append(
            RecordedAction(
                line=line_no,
                step_index=raw_step,
                finalizing=bool(event.get("finalizing", False)),
                action=action,
                status=status,
                pixels=pixels,
                detail=detail if isinstance(detail, str) else "",
                frame_width=frame_width,
                frame_height=frame_height,
            )
        )

    return Trace(
        path=trace_path,
        run_start=run_start,
        plan=plan,
        actions=tuple(actions),
        finish=finish,
        events=tuple(event for _, event in pairs),
    )


def replay_trace(path: str | Path) -> ReplayResult:
    """Re-enact recorded actions as a validated dry-run (never touches input)."""

    trace = load_trace(path)
    # JSONL loaders tolerate NaN/Infinity enough to produce targeted action
    # errors, but replay output must stay strict RFC 8259 JSON.
    for event in trace.events:
        bad = _non_finite_in(event)
        if bad is not None:
            raise TraceError(
                f"{trace.path}: trace event {event.get('type')!r} contains a non-finite "
                f"number ({bad!r}); replay output must be strict JSON"
            )
    steps: list[ReplayStep] = []
    replayed = 0
    skipped = 0
    for index, recorded in enumerate(trace.actions, 1):
        if recorded.status in REPLAYABLE_STATUSES:
            would = f"would {describe_action(recorded.action, recorded.pixels)}"
            steps.append(
                ReplayStep(
                    index=index,
                    recorded=recorded,
                    pixels=recorded.pixels,
                    would=would,
                    skipped_reason=None,
                )
            )
            replayed += 1
        else:
            skipped += 1
            steps.append(
                ReplayStep(
                    index=index,
                    recorded=recorded,
                    pixels=recorded.pixels,
                    would=None,
                    skipped_reason=f"recorded status was {recorded.status!r}; not replayed",
                )
            )
    return ReplayResult(
        trace=trace,
        steps=tuple(steps),
        replayed_count=replayed,
        skipped_count=skipped,
    )
