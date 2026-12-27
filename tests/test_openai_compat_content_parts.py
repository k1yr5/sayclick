"""OpenAI-compatible backend: list content parts that are not text blocks."""

from __future__ import annotations

from typing import Any

from sayclick.backends.base import ChatRequest
from sayclick.backends.openai_compat import OpenAICompatBackend


class _StubHttp:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def post_json(
        self, url: str, payload: dict[str, Any], headers: dict[str, str], backend_label: str
    ) -> dict[str, Any]:
        self.calls.append(
            {"url": url, "payload": payload, "headers": headers, "backend_label": backend_label}
        )
        return self.response


def _backend_with_content(content: list[Any]) -> tuple[OpenAICompatBackend, _StubHttp]:
    http = _StubHttp({"choices": [{"message": {"content": content}}]})
    backend = OpenAICompatBackend(
        planner_model="p",
        fast_model="f",
        base_url="http://127.0.0.1:9/v1",
        api_key=None,
        http=http,  # type: ignore[arg-type]
    )
    return backend, http


def test_content_list_keeps_text_parts_and_ignores_non_text_parts() -> None:
    content = [
        {"type": "text", "text": "first "},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        {"text": "second"},
        {"type": "text", "text": 7},
        {"type": "text"},
        123,
        None,
        " tail",
    ]
    backend, http = _backend_with_content(content)

    result = backend.complete(ChatRequest(system="s", user="u", model="p"))

    assert result == "first second tail"
    assert len(http.calls) == 1
    assert http.calls[0]["url"] == "http://127.0.0.1:9/v1/chat/completions"
    assert http.calls[0]["headers"] == {}


def test_content_list_with_only_non_text_parts_becomes_empty_string() -> None:
    content = [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        {"text": None},
        {"type": "thinking"},
        42,
        None,
    ]
    backend, _ = _backend_with_content(content)

    assert backend.complete(ChatRequest(system="s", user="u", model="p")) == ""
