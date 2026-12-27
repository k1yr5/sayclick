"""Tiny stdlib JSON-over-HTTP client with retries and clean errors."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping, Optional

from .._version import __version__
from ..errors import BackendAuthError, BackendError

RETRYABLE_STATUS = frozenset({408, 409, 425, 429})


def _valid_header_name(name: str) -> bool:
    return bool(name) and all(
        ch.isascii() and (ch.isalnum() or ch in "!#$%&'*+-.^_`|~") for ch in name
    )


def _valid_header_value(value: str) -> bool:
    # Printable ASCII only: rejects CR/LF/NUL/control characters (header
    # injection) and non-ASCII values (latin-1 encoding errors that could echo
    # credential material in a raw ValueError).
    return all(0x20 <= ord(ch) <= 0x7E for ch in value)


def _extract_error_message(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace").strip()
    message = text
    if text:
        try:
            decoded = json.loads(text)
        except (ValueError, RecursionError):
            decoded = None
        if isinstance(decoded, dict):
            err = decoded.get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str):
                message = err["message"]
            elif isinstance(err, str):
                message = err
            elif isinstance(decoded.get("message"), str):
                message = decoded["message"]
            elif isinstance(decoded.get("detail"), str):
                message = decoded["detail"]
        elif isinstance(decoded, str):
            message = decoded
    message = " ".join(message.split())
    if not message:
        return "no response body"
    return message if len(message) <= 300 else message[:297] + "..."


class HttpClient:
    """POST JSON and decode a JSON object response.

    Transport failures and retryable HTTP statuses are retried
    ``max_retries`` times with exponential backoff. Auth failures (401/403)
    are never retried. API keys are only placed in request headers and are
    never included in error messages.
    """

    def __init__(
        self,
        *,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        backoff_s: float = 0.25,
        user_agent: Optional[str] = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout_s = float(timeout_s)
        self.max_retries = max(0, int(max_retries))
        self.backoff_s = max(0.0, float(backoff_s))
        self.user_agent = user_agent or f"sayclick/{__version__}"
        self._sleep = sleeper

    def _backoff(self, attempt: int) -> None:
        delay = self.backoff_s * (2**attempt)
        if delay > 0:
            self._sleep(delay)

    def post_json(
        self,
        url: str,
        payload: Mapping[str, Any],
        headers: Optional[Mapping[str, str]] = None,
        *,
        backend_label: str = "backend",
    ) -> dict[str, Any]:
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(
                "utf-8", errors="backslashreplace"
            )
        except (TypeError, ValueError) as exc:
            raise BackendError(f"Could not encode request for {backend_label}: {exc}") from exc

        request_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": self.user_agent,
        }
        if headers:
            request_headers.update({str(k): str(v) for k, v in headers.items()})
        for header_name, header_value in request_headers.items():
            if not (_valid_header_name(header_name) and _valid_header_value(header_value)):
                # Never include the offending value: it may be an API key.
                raise BackendError(
                    f"{backend_label} request failed: invalid HTTP header "
                    "(control characters and non-ASCII bytes are not allowed)"
                )

        attempts = self.max_retries + 1
        last_error = "unknown error"
        for attempt in range(attempts):
            try:
                request = urllib.request.Request(url, data=body, headers=request_headers, method="POST")
                with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                    raw = response.read()
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                try:
                    error_raw = exc.read()
                except Exception:  # pragma: no cover - defensive
                    error_raw = b""
                message = _extract_error_message(error_raw)
                if status in (401, 403):
                    raise BackendAuthError(
                        f"{backend_label} rejected the request (HTTP {status}): {message}. "
                        "Check your API key and backend settings."
                    ) from exc
                retryable = status in RETRYABLE_STATUS or 500 <= status <= 599
                if retryable:
                    last_error = f"HTTP {status}: {message}"
                    if attempt + 1 < attempts:
                        self._backoff(attempt)
                        continue
                    raise BackendError(
                        f"{backend_label} request failed after {attempts} attempt(s): {last_error}"
                    ) from exc
                raise BackendError(
                    f"{backend_label} request failed with HTTP {status}: {message}"
                ) from exc
            except ValueError:
                # Defense in depth for malformed URLs/requests. Do not include
                # the exception text: it may contain header or URL material.
                raise BackendError(
                    f"{backend_label} request failed: network error: invalid request or URL "
                    f"(url: {url})"
                ) from None
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                reason = getattr(exc, "reason", exc)
                last_error = f"network error: {reason}"
                if attempt + 1 < attempts:
                    self._backoff(attempt)
                    continue
                raise BackendError(
                    f"{backend_label} request failed after {attempts} attempt(s): "
                    f"{last_error} (url: {url})"
                ) from exc

            text = raw.decode("utf-8", errors="replace")
            if text.count("{") + text.count("[") > 512:
                # Guard against deeply nested JSON even on Python 3.13+ where _json
                # handles deeper nesting without raising RecursionError.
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
                                raise BackendError(
                                    f"{backend_label} returned a non-JSON response (url: {url}): nesting is too deep"
                                )
                        elif ch in "}]" and depth > 0:
                            depth -= 1
            try:
                decoded = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError, RecursionError) as exc:
                raise BackendError(
                    f"{backend_label} returned a non-JSON response (url: {url}): {exc}"
                ) from exc
            if not isinstance(decoded, dict):
                raise BackendError(
                    f"{backend_label} returned {type(decoded).__name__} JSON; expected an object"
                )
            return decoded

        # The loop either returns or raises; this guards against future edits.
        raise BackendError(f"{backend_label} request failed: {last_error}")
