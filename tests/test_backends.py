"""Backend adapters: request shapes, response parsing, HTTP errors/retries, factory."""

from __future__ import annotations

import base64
import json
import socket
import urllib.error

import pytest

from conftest import server_base
from sayclick.backends import (
    AnthropicBackend,
    MockBackend,
    OllamaBackend,
    OpenAICompatBackend,
    create_backend,
)
from sayclick.backends import http as http_module
from sayclick.backends.anthropic import messages_endpoint
from sayclick.backends.base import ChatRequest
from sayclick.backends.http import HttpClient, _extract_error_message
from sayclick.config import Config
from sayclick.errors import BackendAuthError, BackendError
from sayclick.perception import frame_b64, frame_data_url
from sayclick.planner import parse_plan
from sayclick.screen import make_synthetic_frame


@pytest.fixture(scope="module")
def frame():
    return make_synthetic_frame(64, 36)


def openai_response(content="ok"):
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def http_zero_retry(**kwargs) -> HttpClient:
    return HttpClient(timeout_s=5, max_retries=0, backoff_s=0, **kwargs)


# ---------------------------------------------------------------------------
# Mock backend
# ---------------------------------------------------------------------------


def test_mock_backend_plan_decide_and_repair() -> None:
    backend = MockBackend()
    assert backend.name == "mock"
    assert backend.planner_model == "mock-planner" and backend.fast_model == "mock-fast"

    plan_text = backend.complete(
        ChatRequest(system="s", user="u", model="mock-planner", purpose="plan", context={"goal": "Open the demo"})
    )
    plan = parse_plan(plan_text)
    assert plan.goal == "Open the demo"
    assert len(plan.steps) == 3
    assert [s.hint.kind for s in plan.steps if s.hint] == ["move", "click", "scroll"]
    assert "3-step" in plan.summary

    step_context = {
        "intent": plan.steps[0].intent,
        "hint": {"action": "move", "x": 0.42, "y": 0.36},
    }
    first = backend.complete(
        ChatRequest(
            system="s",
            user="u",
            model="mock-fast",
            purpose="decide",
            context={"step_index": 0, "step": step_context, "finalizing": False},
        )
    )
    assert '"action": "move"' in first
    assert '"step_complete": true' in first

    done = backend.complete(
        ChatRequest(
            system="s",
            user="u",
            model="mock-fast",
            purpose="decide",
            context={"step_index": 3, "step": None, "finalizing": True},
        )
    )
    assert '"action": "done"' in done

    # Repair calls are re-dispatched using the original purpose/context.
    repaired = backend.complete(
        ChatRequest(
            system="s",
            user="fix this",
            model="mock-fast",
            purpose="repair",
            context={"original_purpose": "plan", "original_context": {"goal": "Repaired goal"}},
        )
    )
    assert parse_plan(repaired).goal == "Repaired goal"

    fallback = backend.complete(
        ChatRequest(
            system="s",
            user="u",
            model="mock-fast",
            purpose="decide",
            context={"step_index": 1, "step": {"intent": "No hint"}, "finalizing": False},
        )
    )
    assert '"x": 0.5' in fallback and '"action": "move"' in fallback

    generic = backend.complete(ChatRequest(system="s", user="u", model="mock-planner", purpose="chat"))
    assert "mock backend" in generic
    fallback_goal = parse_plan(
        backend.complete(ChatRequest(system="s", user="u", model="mock-planner", purpose="plan", context={}))
    )
    assert fallback_goal.goal == "Complete the simulated three-step demo task"


# ---------------------------------------------------------------------------
# OpenAI-compatible backend
# ---------------------------------------------------------------------------


def test_openai_request_shape_and_response(http_server, frame) -> None:
    http_server.responses.append((200, openai_response("hello model")))
    backend = OpenAICompatBackend(
        planner_model="planner-m",
        fast_model="fast-m",
        base_url=server_base(http_server) + "/v1/",
        api_key="sk-test-key",
        http=http_zero_retry(),
    )
    assert backend.endpoint == server_base(http_server) + "/v1/chat/completions"
    result = backend.complete(
        ChatRequest(system="SYS", user="USER", model="planner-m", image=frame, max_tokens=321)
    )
    assert result == "hello model"
    assert len(http_server.requests) == 1
    captured = http_server.requests[0]
    assert captured["path"] == "/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer sk-test-key"
    assert captured["headers"]["content-type"] == "application/json"
    assert captured["headers"]["user-agent"].startswith("sayclick/")
    payload = captured["json"]
    assert payload["model"] == "planner-m"
    assert payload["temperature"] == 0
    assert payload["max_tokens"] == 321
    assert payload["messages"][0] == {"role": "system", "content": "SYS"}
    assert payload["messages"][1] == {
        "role": "user",
        "content": [
            {"type": "text", "text": "USER"},
            {"type": "image_url", "image_url": {"url": frame_data_url(frame)}},
        ],
    }
    # The data URL carries the exact frame bytes.
    image_url = payload["messages"][1]["content"][1]["image_url"]["url"]
    assert base64.b64decode(image_url.split(",", 1)[1]) == frame.image_bytes


def test_openai_text_only_no_key_and_alternate_content(http_server, frame) -> None:
    backend = OpenAICompatBackend(
        planner_model="p",
        fast_model="f",
        base_url=server_base(http_server) + "/v1",
        api_key=None,
        http=http_zero_retry(),
    )
    http_server.responses.append((200, openai_response("plain")))
    assert backend.complete(ChatRequest(system="s", user="u", model="p")) == "plain"
    captured = http_server.requests[0]
    assert "authorization" not in captured["headers"]
    assert captured["json"]["messages"][1]["content"] == "u"

    # Content as a list of text parts.
    http_server.responses.append(
        (200, {"choices": [{"message": {"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}, "c"]}}]})
    )
    assert backend.complete(ChatRequest(system="s", user="u", model="p")) == "abc"

    # Null content becomes an empty string (caller will repair).
    http_server.responses.append((200, {"choices": [{"message": {"content": None}}]}))
    assert backend.complete(ChatRequest(system="s", user="u", model="p")) == ""

    # Unexpected content type is a malformed response.
    http_server.responses.append((200, {"choices": [{"message": {"content": 42}}]}))
    with pytest.raises(BackendError, match="message.content has unexpected type"):
        backend.complete(ChatRequest(system="s", user="u", model="p"))

    # Image-bearing request built by build_payload without sending it.
    payload = backend.build_payload(ChatRequest(system="s", user="u", model="p", image=frame, max_tokens=0))
    assert payload["max_tokens"] == 1
    assert payload["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"choices": []},
        {"choices": "nope"},
        {"choices": ["not a dict"]},
        {"choices": [{}]},
        {"choices": [{"message": "not a dict"}]},
    ],
)
def test_openai_rejects_malformed_envelopes(http_server, response) -> None:
    http_server.responses.append((200, response))
    backend = OpenAICompatBackend(
        planner_model="p", fast_model="f", base_url=server_base(http_server), http=http_zero_retry()
    )
    with pytest.raises(BackendError, match="malformed response"):
        backend.complete(ChatRequest(system="s", user="u", model="p"))


def test_openai_http_errors_and_retries(http_server) -> None:
    backend = OpenAICompatBackend(
        planner_model="p",
        fast_model="f",
        base_url=server_base(http_server) + "/v1",
        api_key="sk-test-secret",
        http=http_zero_retry(),
    )

    # 401 is not retried and does not leak the key.
    http_server.responses.append((401, {"error": {"message": "Incorrect API key provided"}}))
    with pytest.raises(BackendAuthError) as excinfo:
        backend.complete(ChatRequest(system="s", user="u", model="p"))
    message = str(excinfo.value)
    assert "openai rejected the request (HTTP 401)" in message
    assert "Incorrect API key provided" in message
    assert "Check your API key" in message
    assert "sk-test-secret" not in message
    assert len(http_server.requests) == 1

    http_server.responses.append((403, {"error": "forbidden"}))
    with pytest.raises(BackendAuthError, match="HTTP 403\\): forbidden"):
        backend.complete(ChatRequest(system="s", user="u", model="p"))

    # Other 4xx errors are clean BackendErrors, no retry.
    http_server.responses.append((400, {"error": {"message": "model not found"}}))
    with pytest.raises(BackendError, match="HTTP 400: model not found"):
        backend.complete(ChatRequest(system="s", user="u", model="p"))

    # 429 is retryable.
    http_server.responses.extend([(429, {"error": "rate limited"}), (200, openai_response("after retry"))])
    retrying = OpenAICompatBackend(
        planner_model="p",
        fast_model="f",
        base_url=server_base(http_server) + "/v1",
        http=HttpClient(timeout_s=5, max_retries=1, backoff_s=0),
    )
    assert retrying.complete(ChatRequest(system="s", user="u", model="p")) == "after retry"

    # 5xx exhausts retries.
    http_server.responses.extend([(500, {"error": "boom"}), (502, "bad gateway"), (503, {"detail": "overloaded"})])
    with pytest.raises(BackendError, match="request failed after 3 attempt\\(s\\): HTTP 503: overloaded"):
        retrying2 = OpenAICompatBackend(
            planner_model="p",
            fast_model="f",
            base_url=server_base(http_server) + "/v1",
            http=HttpClient(timeout_s=5, max_retries=2, backoff_s=0),
        )
        retrying2.complete(ChatRequest(system="s", user="u", model="p"))

    # Empty error body.
    http_server.responses.append((400, b""))
    with pytest.raises(BackendError, match="HTTP 400: no response body"):
        backend.complete(ChatRequest(system="s", user="u", model="p"))

    # Non-JSON 200 response.
    http_server.responses.append((200, "{not json"))
    with pytest.raises(BackendError, match="non-JSON response"):
        backend.complete(ChatRequest(system="s", user="u", model="p"))

    # JSON that is not an object.
    http_server.responses.append((200, [1, 2]))
    with pytest.raises(BackendError, match="returned list JSON; expected an object"):
        backend.complete(ChatRequest(system="s", user="u", model="p"))


def test_http_client_backoff_and_sleeper(http_server) -> None:
    sleeps: list[float] = []
    http_server.responses.extend(
        [(500, {"error": "one"}), (500, {"error": "two"}), (200, openai_response("third time lucky"))]
    )
    client = HttpClient(timeout_s=5, max_retries=2, backoff_s=0.25, sleeper=sleeps.append)
    backend = OpenAICompatBackend(
        planner_model="p", fast_model="f", base_url=server_base(http_server), http=client
    )
    assert backend.complete(ChatRequest(system="s", user="u", model="p")) == "third time lucky"
    assert sleeps == [0.25, 0.5]
    assert len(http_server.requests) == 3


def test_http_client_connection_refused_is_clean() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    client = HttpClient(timeout_s=1.5, max_retries=0, backoff_s=0)
    with pytest.raises(BackendError, match="request failed after 1 attempt\\(s\\): network error"):
        client.post_json(f"http://127.0.0.1:{port}/v1/chat/completions", {"a": 1}, backend_label="openai")


@pytest.mark.parametrize("url", ["not-a-url", "localhost:11434/v1", "http://[bad"])
def test_http_client_malformed_urls_are_clean_backend_errors(url: str) -> None:
    # Request construction itself raises ValueError for these; it must be
    # reported like any other invalid request, not leak as a raw ValueError.
    client = HttpClient(max_retries=0)
    with pytest.raises(BackendError, match="network error"):
        client.post_json(url, {"a": 1}, backend_label="openai")


def test_http_client_encode_error_and_error_message_helpers() -> None:
    client = HttpClient(max_retries=0)
    with pytest.raises(BackendError, match="Could not encode request for openai"):
        client.post_json("http://127.0.0.1:1", {"bad": object()}, backend_label="openai")
    assert _extract_error_message(b"") == "no response body"
    assert _extract_error_message(b'{"error": {"message": "  bad   things  "}}') == "bad things"
    assert _extract_error_message(b'{"error": "oops"}') == "oops"
    assert _extract_error_message(b'{"message": "m"}') == "m"
    assert _extract_error_message(b'{"detail": "d"}') == "d"
    assert _extract_error_message(b'"quoted string error"') == "quoted string error"
    assert _extract_error_message(b"plain error text") == "plain error text"
    long_message = _extract_error_message(("x" * 500).encode())
    assert len(long_message) == 300 and long_message.endswith("...")


def test_http_client_rejects_bad_headers_without_echoing_secret_values() -> None:
    client = HttpClient(max_retries=0)
    secret = "sk-secret\r\nX-Injected: 1"
    with pytest.raises(BackendError, match="invalid HTTP header") as excinfo:
        client.post_json(
            "http://127.0.0.1:1",
            {"a": 1},
            {"Authorization": "Bearer " + secret},
            backend_label="openai",
        )
    assert secret not in str(excinfo.value)
    assert "sk-secret" not in str(excinfo.value)

    with pytest.raises(BackendError, match="invalid HTTP header"):
        client.post_json("http://127.0.0.1:1", {"a": 1}, {"X-Café": "ok"}, backend_label="openai")


# ---------------------------------------------------------------------------
# Anthropic backend
# ---------------------------------------------------------------------------


def test_messages_endpoint_normalization() -> None:
    assert messages_endpoint("https://api.anthropic.com") == "https://api.anthropic.com/v1/messages"
    assert messages_endpoint("https://api.anthropic.com/") == "https://api.anthropic.com/v1/messages"
    assert messages_endpoint("https://api.anthropic.com/v1") == "https://api.anthropic.com/v1/messages"
    assert messages_endpoint("https://api.anthropic.com/v1/") == "https://api.anthropic.com/v1/messages"
    assert (
        messages_endpoint("https://proxy.example/v1/messages") == "https://proxy.example/v1/messages"
    )


def test_anthropic_request_shape_and_response(http_server, frame) -> None:
    http_server.responses.append(
        (
            200,
            {
                "content": [
                    {"type": "text", "text": "part one "},
                    {"type": "thinking", "thinking": "ignored"},
                    {"type": "text", "text": "part two"},
                ]
            },
        )
    )
    backend = AnthropicBackend(
        planner_model="planner-claude",
        fast_model="fast-claude",
        base_url=server_base(http_server),
        api_key="ak-test",
        http=http_zero_retry(),
    )
    response = backend.complete(
        ChatRequest(system="SYS", user="USER", model="planner-claude", image=frame, max_tokens=456)
    )
    assert response == "part one part two"
    captured = http_server.requests[0]
    assert captured["path"] == "/v1/messages"
    assert captured["headers"]["x-api-key"] == "ak-test"
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    assert captured["headers"]["content-type"] == "application/json"
    payload = captured["json"]
    assert payload["model"] == "planner-claude"
    assert payload["max_tokens"] == 456
    assert payload["system"] == "SYS"
    assert payload["temperature"] == 0
    content = payload["messages"][0]["content"]
    assert payload["messages"][0]["role"] == "user"
    assert content[0] == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": frame_b64(frame)},
    }
    assert content[1] == {"type": "text", "text": "USER"}


def test_anthropic_base_v1_text_only_and_custom_version(http_server) -> None:
    backend = AnthropicBackend(
        planner_model="c",
        fast_model="c",
        base_url=server_base(http_server) + "/v1/",
        api_key="ak",
        anthropic_version="2024-01-01",
        http=http_zero_retry(),
    )
    assert backend.endpoint == server_base(http_server) + "/v1/messages"
    http_server.responses.append((200, {"content": []}))
    assert backend.complete(ChatRequest(system="s", user="u", model="c", max_tokens=0)) == ""
    captured = http_server.requests[0]
    assert captured["path"] == "/v1/messages"
    assert captured["headers"]["anthropic-version"] == "2024-01-01"
    assert captured["json"]["messages"][0]["content"] == [{"type": "text", "text": "u"}]
    assert captured["json"]["max_tokens"] == 1

    # Non-text blocks only -> empty string, which triggers repair upstream.
    http_server.responses.append((200, {"content": [{"type": "thinking", "thinking": "hmm"}]}))
    assert backend.complete(ChatRequest(system="s", user="u", model="c")) == ""


def test_anthropic_errors(http_server) -> None:
    with pytest.raises(BackendAuthError, match="ANTHROPIC_API_KEY"):
        AnthropicBackend(planner_model="c", fast_model="c", base_url="http://x", api_key=None)

    backend = AnthropicBackend(
        planner_model="c",
        fast_model="c",
        base_url=server_base(http_server),
        api_key="ak",
        http=http_zero_retry(),
    )
    http_server.responses.append((401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}))
    with pytest.raises(BackendAuthError, match="anthropic rejected the request \\(HTTP 401\\): invalid x-api-key"):
        backend.complete(ChatRequest(system="s", user="u", model="c"))

    http_server.responses.append((200, {"id": "msg"}))
    with pytest.raises(BackendError, match="missing content blocks"):
        backend.complete(ChatRequest(system="s", user="u", model="c"))

    http_server.responses.append((200, {"content": "nope"}))
    with pytest.raises(BackendError, match="missing content blocks"):
        backend.complete(ChatRequest(system="s", user="u", model="c"))


# ---------------------------------------------------------------------------
# Ollama backend
# ---------------------------------------------------------------------------


def test_ollama_request_shape_and_response(http_server, frame) -> None:
    http_server.responses.append(
        (200, {"model": "qwen2.5vl:7b", "message": {"role": "assistant", "content": '{"ok": true}'}, "done": True})
    )
    backend = OllamaBackend(
        planner_model="qwen2.5vl:7b",
        fast_model="qwen2.5vl:3b",
        base_url=server_base(http_server) + "/",
        http=http_zero_retry(),
    )
    assert backend.endpoint == server_base(http_server) + "/api/chat"
    result = backend.complete(
        ChatRequest(system="SYS", user="USER", model="qwen2.5vl:7b", image=frame, max_tokens=222)
    )
    assert result == '{"ok": true}'
    captured = http_server.requests[0]
    assert captured["path"] == "/api/chat"
    assert "authorization" not in captured["headers"]
    payload = captured["json"]
    assert payload["model"] == "qwen2.5vl:7b"
    assert payload["stream"] is False
    assert payload["format"] == "json"
    assert payload["options"] == {"temperature": 0, "num_predict": 222}
    assert payload["messages"][0] == {"role": "system", "content": "SYS"}
    assert payload["messages"][1] == {"role": "user", "content": "USER", "images": [frame_b64(frame)]}


def test_ollama_text_only_optional_key_and_errors(http_server) -> None:
    backend = OllamaBackend(
        planner_model="m",
        fast_model="m",
        base_url=server_base(http_server),
        api_key="optional-secret",
        http=http_zero_retry(),
    )
    http_server.responses.append((200, {"message": {"content": "plain"}}))
    assert backend.complete(ChatRequest(system="s", user="u", model="m", max_tokens=0)) == "plain"
    captured = http_server.requests[0]
    assert captured["headers"]["authorization"] == "Bearer optional-secret"
    assert captured["json"]["messages"][1] == {"role": "user", "content": "u"}
    assert captured["json"]["options"]["num_predict"] == 1

    http_server.responses.append((200, {"done": True}))
    with pytest.raises(BackendError, match="missing message.content"):
        backend.complete(ChatRequest(system="s", user="u", model="m"))

    http_server.responses.append((200, {"message": {"content": 5}}))
    with pytest.raises(BackendError, match="missing message.content"):
        backend.complete(ChatRequest(system="s", user="u", model="m"))

    http_server.responses.append((404, {"error": "model 'm' not found, try pulling it first"}))
    with pytest.raises(BackendError, match="HTTP 404: model 'm' not found"):
        backend.complete(ChatRequest(system="s", user="u", model="m"))


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def test_factory_builds_mock_backend_with_configured_models() -> None:
    config = Config(backend="mock", planner_model="my-planner", fast_model="my-fast")
    backend = create_backend(config)
    assert isinstance(backend, MockBackend)
    assert backend.planner_model == "my-planner"
    assert backend.fast_model == "my-fast"


def test_factory_openai_requires_key_for_remote_but_not_loopback() -> None:
    remote = Config(backend="openai")
    with pytest.raises(BackendAuthError) as excinfo:
        create_backend(remote)
    message = str(excinfo.value)
    assert "Missing API key for backend 'openai'" in message
    assert "OPENAI_API_KEY" in message and "SAYCLICK_API_KEY" in message
    assert "--backend mock" in message

    local = Config(backend="openai", base_url="http://127.0.0.1:1234/v1")
    backend = create_backend(local)
    assert isinstance(backend, OpenAICompatBackend)
    assert backend.api_key is None
    assert backend.endpoint == "http://127.0.0.1:1234/v1/chat/completions"

    keyed = Config(
        backend="openai",
        api_key="sk-x",
        planner_model="pm",
        fast_model="fm",
        request_timeout_s=12.0,
        max_retries=4,
    )
    backend = create_backend(keyed)
    assert isinstance(backend, OpenAICompatBackend)
    assert (backend.planner_model, backend.fast_model) == ("pm", "fm")
    assert backend.endpoint == "https://api.openai.com/v1/chat/completions"
    assert backend.http.timeout_s == 12.0
    assert backend.http.max_retries == 4


def test_factory_anthropic_and_ollama() -> None:
    with pytest.raises(BackendAuthError, match="ANTHROPIC_API_KEY"):
        create_backend(Config(backend="anthropic"))

    anthropic = create_backend(Config(backend="anthropic", api_key="ak"))
    assert isinstance(anthropic, AnthropicBackend)
    assert anthropic.planner_model == "claude-sonnet-4-5"
    assert anthropic.fast_model == "claude-haiku-4-5"
    assert anthropic.endpoint == "https://api.anthropic.com/v1/messages"

    ollama = create_backend(Config(backend="ollama"))
    assert isinstance(ollama, OllamaBackend)
    assert ollama.endpoint == "http://127.0.0.1:11434/api/chat"
    assert ollama.planner_model == "qwen2.5vl:7b"
    assert ollama.fast_model == "qwen2.5vl:3b"
    assert ollama.api_key is None


def _fake_json_response(body: bytes):
    class FakeResponse:
        def read(self) -> bytes:
            return body

        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *exc: object) -> bool:
            return False

    return FakeResponse()


def test_http_client_retries_after_network_error_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    calls: list[str] = []
    url = "http://127.0.0.1:9/v1/chat/completions"
    outcomes: list[object] = [
        urllib.error.URLError("temporary dns blip"),
        json.dumps(openai_response("recovered")).encode("utf-8"),
    ]

    def fake_urlopen(request, timeout=None):
        calls.append(request.full_url)
        outcome = outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return _fake_json_response(outcome)

    monkeypatch.setattr(http_module.urllib.request, "urlopen", fake_urlopen)
    client = HttpClient(timeout_s=5, max_retries=2, backoff_s=0.25, sleeper=sleeps.append)

    result = client.post_json(url, {"a": 1}, backend_label="openai")

    assert result == openai_response("recovered")
    assert calls == [url, url]
    assert sleeps == [0.25]


def test_http_client_network_error_exhausts_retries_and_reports_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    attempts: list[str] = []
    url = "http://127.0.0.1:9/v1/chat/completions"

    def fake_urlopen(request, timeout=None):
        attempts.append(request.full_url)
        raise urllib.error.URLError("connection reset")

    monkeypatch.setattr(http_module.urllib.request, "urlopen", fake_urlopen)
    client = HttpClient(timeout_s=5, max_retries=2, backoff_s=0.25, sleeper=sleeps.append)

    with pytest.raises(BackendError) as exc_info:
        client.post_json(url, {"a": 1}, backend_label="openai")

    message = str(exc_info.value)
    assert "request failed after 3 attempt(s): network error: connection reset" in message
    assert f"(url: {url})" in message
    assert len(attempts) == 3
    assert sleeps == [0.25, 0.5]


def test_http_client_parses_wide_json_with_escaped_braces_inside_strings(monkeypatch: pytest.MonkeyPatch) -> None:
    # More than 512 braces/brackets in total force the nesting scanner to run.
    # The string value is full of escaped quotes, backslashes, and brace
    # characters that must not be counted as structure.
    noisy = 'he said \\"hi\\" {not json} [still text] ' * 150
    payload = {"text": noisy, "items": [{"i": str(i)} for i in range(250)]}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    assert raw.count(b"{") + raw.count(b"[") > 512

    def fake_urlopen(request, timeout=None):
        return _fake_json_response(raw)

    monkeypatch.setattr(http_module.urllib.request, "urlopen", fake_urlopen)
    client = HttpClient(timeout_s=5, max_retries=0, backoff_s=0)

    assert client.post_json("http://127.0.0.1:9/v1/chat/completions", {"a": 1}, backend_label="openai") == payload
