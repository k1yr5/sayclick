"""Anthropic Messages API backend."""

from __future__ import annotations

from typing import Any, Optional

from ..config import missing_key_hint
from ..errors import BackendAuthError, BackendError
from ..perception import frame_b64
from .base import Backend, ChatRequest
from .http import HttpClient

ANTHROPIC_VERSION = "2023-06-01"


def messages_endpoint(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/v1/messages"):
        return base
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


class AnthropicBackend(Backend):
    name = "anthropic"

    def __init__(
        self,
        *,
        planner_model: str,
        fast_model: str,
        base_url: str,
        api_key: Optional[str],
        timeout_s: float = 30.0,
        max_retries: int = 2,
        backoff_s: float = 0.25,
        http: Optional[HttpClient] = None,
        anthropic_version: str = ANTHROPIC_VERSION,
    ) -> None:
        if not api_key:
            raise BackendAuthError(missing_key_hint("anthropic"))
        self.name = "anthropic"
        self.planner_model = planner_model
        self.fast_model = fast_model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.anthropic_version = anthropic_version
        self.http = http or HttpClient(
            timeout_s=timeout_s, max_retries=max_retries, backoff_s=backoff_s
        )

    @property
    def endpoint(self) -> str:
        return messages_endpoint(self.base_url)

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key or "",
            "anthropic-version": self.anthropic_version,
            "content-type": "application/json",
        }

    def build_payload(self, request: ChatRequest) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        if request.image is not None:
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": request.image.media_type,
                        "data": frame_b64(request.image),
                    },
                }
            )
        content.append({"type": "text", "text": request.user})
        return {
            "model": request.model,
            "max_tokens": max(1, int(request.max_tokens)),
            "system": request.system,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0,
        }

    def complete(self, request: ChatRequest) -> str:
        payload = self.build_payload(request)
        data = self.http.post_json(
            self.endpoint, payload, self._headers(), backend_label=self.name
        )
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise BackendError(
                "anthropic returned a malformed response: missing content blocks"
            )
        parts: list[str] = []
        for block in blocks:
            if (
                isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ):
                parts.append(block["text"])
        return "".join(parts)
