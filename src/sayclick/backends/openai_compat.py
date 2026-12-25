"""OpenAI-compatible chat-completions backend.

Works with OpenAI itself as well as any OpenAI-compatible server (vLLM,
LM Studio, llama.cpp server, local gateways) by changing ``base_url``.
"""

from __future__ import annotations

from typing import Any, Optional

from ..errors import BackendError
from ..perception import frame_data_url
from .base import Backend, ChatRequest
from .http import HttpClient


class OpenAICompatBackend(Backend):
    name = "openai"

    def __init__(
        self,
        *,
        planner_model: str,
        fast_model: str,
        base_url: str,
        api_key: Optional[str] = None,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        backoff_s: float = 0.25,
        http: Optional[HttpClient] = None,
        name: str = "openai",
    ) -> None:
        self.name = name
        self.planner_model = planner_model
        self.fast_model = fast_model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.http = http or HttpClient(
            timeout_s=timeout_s, max_retries=max_retries, backoff_s=backoff_s
        )

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        return {"Authorization": f"Bearer {self.api_key}"}

    def build_payload(self, request: ChatRequest) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": request.system}]
        if request.image is not None:
            user_content: Any = [
                {"type": "text", "text": request.user},
                {"type": "image_url", "image_url": {"url": frame_data_url(request.image)}},
            ]
        else:
            user_content = request.user
        messages.append({"role": "user", "content": user_content})
        return {
            "model": request.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max(1, int(request.max_tokens)),
        }

    def complete(self, request: ChatRequest) -> str:
        payload = self.build_payload(request)
        data = self.http.post_json(
            self.endpoint, payload, self._headers(), backend_label=self.name
        )
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise BackendError(
                f"{self.name} returned a malformed response: missing choices[0]"
            )
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise BackendError(
                f"{self.name} returned a malformed response: choices[0].message is missing"
            )
        content = message.get("content")
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
            return "".join(parts)
        raise BackendError(
            f"{self.name} returned a malformed response: message.content has unexpected type"
        )
