"""Local Ollama backend using the native ``/api/chat`` endpoint."""

from __future__ import annotations

from typing import Any, Optional

from ..errors import BackendError
from ..perception import frame_b64
from .base import Backend, ChatRequest
from .http import HttpClient


class OllamaBackend(Backend):
    name = "ollama"

    def __init__(
        self,
        *,
        planner_model: str,
        fast_model: str,
        base_url: str = "http://127.0.0.1:11434",
        api_key: Optional[str] = None,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        backoff_s: float = 0.25,
        http: Optional[HttpClient] = None,
    ) -> None:
        self.name = "ollama"
        self.planner_model = planner_model
        self.fast_model = fast_model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.http = http or HttpClient(
            timeout_s=timeout_s, max_retries=max_retries, backoff_s=backoff_s
        )

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/api/chat"

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        return {"Authorization": f"Bearer {self.api_key}"}

    def build_payload(self, request: ChatRequest) -> dict[str, Any]:
        user_message: dict[str, Any] = {"role": "user", "content": request.user}
        if request.image is not None:
            user_message["images"] = [frame_b64(request.image)]
        return {
            "model": request.model,
            "messages": [
                {"role": "system", "content": request.system},
                user_message,
            ],
            "stream": False,
            "format": "json",
            "options": {
                "temperature": 0,
                "num_predict": max(1, int(request.max_tokens)),
            },
        }

    def complete(self, request: ChatRequest) -> str:
        payload = self.build_payload(request)
        data = self.http.post_json(
            self.endpoint, payload, self._headers(), backend_label=self.name
        )
        message = data.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise BackendError(
                "ollama returned a malformed response: missing message.content "
                f"(is the Ollama server running at {self.base_url}?)"
            )
        return message["content"]
