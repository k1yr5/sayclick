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


def _extract_error_message(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace").strip()
    message = text
    if text:
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError:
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
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise BackendError(f"Could not encode request for {backend_label}: {exc}") from exc

        request_headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": self.user_agent,
        }
        if headers:
            request_headers.update({str(k): str(v) for k, v in headers.items()})

        attempts = self.max_retries + 1
        last_error = "unknown error"
        for attempt in range(attempts):
            request = urllib.request.Request(url, data=body, headers=request_headers, method="POST")
            try:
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

            try:
                decoded = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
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
