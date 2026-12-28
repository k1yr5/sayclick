"""Robust JSON extraction and the shared repair-retry loop."""

from __future__ import annotations

import json
from typing import Any, Callable, Optional, TypeVar

from .backends.base import Backend, ChatRequest
from .errors import ModelFormatError, SchemaError
from .prompts import REPAIR_SYSTEM
from .screen import ScreenFrame

T = TypeVar("T")
EventSink = Callable[[str, dict[str, Any]], None]


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"non-standard JSON constant {value!r} is not allowed")


def _fenced_inner(text: str) -> Optional[str]:
    """Return the text between an outer ``` fence pair, or None if unfenced."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return None
    first_newline = stripped.find("\n")
    if first_newline == -1:
        return None
    closing = stripped.rfind("```")
    if closing <= first_newline:
        return None
    inner = stripped[first_newline + 1 : closing].strip()
    return inner or None


def _scan_roots(source: str, *, track_strings: bool = True) -> tuple[list[list[Any]], bool]:
    """Build the brace nesting forest. Returns ``(roots, unterminated_string)``."""

    if source.startswith("["):
        raise SchemaError("expected a single JSON object, got a JSON array; do not wrap it in a list")

    # Build the brace nesting forest in one linear pass. Quotes only matter
    # once at least one "{" is open, so prose quotes before an object are ignored.
    roots: list[list[Any]] = []
    stack: list[list[Any]] = []
    in_string = False
    escaped = False
    for index, ch in enumerate(source):
        if in_string and track_strings:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == "{":
            # Node layout: [start index, end index or -1 if unclosed, children].
            node: list[Any] = [index, -1, []]
            if stack:
                stack[-1][2].append(node)
            else:
                roots.append(node)
            stack.append(node)
            in_string = False
            escaped = False
        elif ch == "}" and stack:
            node = stack.pop()
            node[1] = index
        elif ch == '"' and stack and track_strings:
            in_string = True
            escaped = False

    return roots, in_string

def _first_object(roots: list[list[Any]], source: str) -> tuple[Optional[dict[str, Any]], Optional[Exception], Optional[str]]:
    # Walk candidates in source order without recursion. A balanced node is
    # tried once; if it fails to parse, its descendants are skipped (matching
    # the old "jump past this object" behavior). Unclosed nodes are transparent,
    # so a stray "{" in prose does not hide a later complete object.
    parse_error: Optional[Exception] = None
    non_object_error: Optional[str] = None
    pending: list[list[Any]] = list(reversed(roots))
    while pending:
        node = pending.pop()
        start, end, children = node
        if end == -1:
            pending.extend(reversed(children))
            continue
        candidate = source[start : end + 1]
        try:
            decoded = json.loads(candidate, parse_constant=_reject_json_constant)
        except (json.JSONDecodeError, ValueError, RecursionError) as exc:
            if parse_error is None:
                parse_error = exc
            continue
        if isinstance(decoded, dict):
            return decoded, None, None
        if non_object_error is None:
            non_object_error = f"expected a JSON object, got {type(decoded).__name__}"
    return None, parse_error, non_object_error

def _object_from_source(source: str) -> dict[str, Any]:
    roots, unterminated_string = _scan_roots(source)
    found, parse_error, non_object_error = _first_object(roots, source)
    if found is not None:
        return found
    if unterminated_string:
        # A stray "{" in prose followed by an odd number of prose quotes made
        # the scanner treat the rest of the reply as one string, hiding any
        # later complete object. Only in that failed case, rescan without
        # quote tracking so a balanced object after the prose is still found.
        retry_roots, _ = _scan_roots(source, track_strings=False)
        retry_found, retry_error, retry_non_object = _first_object(retry_roots, source)
        if retry_found is not None:
            return retry_found
        if non_object_error is None:
            non_object_error = retry_non_object
        if parse_error is None:
            parse_error = retry_error

    if parse_error is not None:
        raise SchemaError(f"could not parse JSON object: {parse_error}") from parse_error
    if non_object_error is not None:
        raise SchemaError(non_object_error)
    raise SchemaError("no JSON object found in model output")


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first valid JSON object from raw model text.

    Handles plain JSON, fenced code blocks, and prose around the object.
    Balanced-brace scanning respects strings and escapes, so braces inside
    text values do not confuse it. Raises :class:`SchemaError` otherwise.
    """

    if not isinstance(text, str):
        raise SchemaError(f"expected model text, got {type(text).__name__}")
    stripped = text.lstrip()
    while stripped.startswith("\ufeff"):
        stripped = stripped[1:].lstrip()
    full = stripped.strip()
    if not full:
        raise SchemaError("model returned an empty response; expected a JSON object")
    inner = _fenced_inner(stripped)
    if inner is None:
        return _object_from_source(full)
    try:
        return _object_from_source(inner)
    except SchemaError as fenced_error:
        # The fence does not always wrap the object itself: a model may put an
        # explanation in the fence and the JSON after it, or keep a broken JSON
        # attempt in the fence and correct itself further down. Only the fenced
        # text has been tried so far, so retry on the whole reply before giving
        # up. A fenced JSON array is still rejected as such.
        if inner.startswith("["):
            raise
        try:
            return _object_from_source(full)
        except SchemaError:
            raise fenced_error from None


def _clip(text: str, limit: int) -> str:
    text = text if isinstance(text, str) else repr(text)
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3] + "..."


def _preview(text: str, limit: int = 240) -> str:
    rendered = text if isinstance(text, str) else repr(text)
    preview = " ".join(rendered.split())
    return _clip(preview, limit)


def build_repair_prompt(
    original_user: str, bad_output: str, error: str, schema_hint: str
) -> str:
    return (
        "The previous response could not be used.\n\n"
        f"Original request:\n{_clip(original_user, 1500)}\n\n"
        f"Your previous output:\n```\n{_clip(bad_output, 2000)}\n```\n\n"
        f"Error: {error}\n\n"
        f"Required output format:\n{schema_hint}\n\n"
        "Return ONLY the corrected JSON object now. No markdown fences, no commentary."
    )


def complete_json(
    backend: Backend,
    *,
    model: str,
    system: str,
    user: str,
    purpose: str,
    parser: Callable[[str], T],
    schema_hint: str,
    context: Optional[dict[str, Any]] = None,
    image: Optional[ScreenFrame] = None,
    max_tokens: int = 1024,
    max_retries: int = 2,
    on_event: Optional[EventSink] = None,
    label: str = "model",
) -> T:
    """Call the backend and parse JSON, repairing malformed output on failure.

    The first call uses the original system/user prompt and optional image.
    Each failed parse triggers a text-only repair turn describing the error
    and the previous output. After ``max_retries`` repair turns, a clean
    :class:`ModelFormatError` is raised.
    """

    base_context = dict(context or {})
    raw = backend.complete(
        ChatRequest(
            system=system,
            user=user,
            model=model,
            purpose=purpose,
            image=image,
            context=dict(base_context),
            max_tokens=max_tokens,
        )
    )

    attempts = max(0, int(max_retries)) + 1
    for attempt in range(attempts):
        try:
            return parser(raw)
        except SchemaError as exc:
            if attempt + 1 >= attempts:
                raise ModelFormatError(
                    f"{label} could not produce valid JSON after {attempts} attempt(s): {exc}",
                    raw_output=raw if isinstance(raw, str) else repr(raw),
                ) from exc
            repair_number = attempt + 1
            if on_event is not None:
                on_event(
                    "model_repair",
                    {
                        "label": label,
                        "attempt": repair_number,
                        "max_attempts": attempts,
                        "error": str(exc),
                        "raw_preview": _preview(raw),
                    },
                )
            repair_prompt = build_repair_prompt(user, raw, str(exc), schema_hint)
            raw = backend.complete(
                ChatRequest(
                    system=REPAIR_SYSTEM,
                    user=repair_prompt,
                    model=model,
                    purpose="repair",
                    image=None,
                    context={
                        "original_purpose": purpose,
                        "original_context": dict(base_context),
                        "repair_attempt": repair_number,
                        "error": str(exc),
                    },
                    max_tokens=max_tokens,
                )
            )

    # Unreachable: the loop returns or raises on its final iteration.
    raise ModelFormatError(f"{label} could not produce valid JSON", raw_output="")
