"""Shared pytest fixtures and fakes (no API keys, displays, or network needed)."""

from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sayclick.backends.base import Backend, ChatRequest  # noqa: E402


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove ambient sayclick/provider credentials so tests are deterministic."""

    for key in list(os.environ):
        if key.startswith("SAYCLICK_") or key in (
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "OLLAMA_API_KEY",
        ):
            monkeypatch.delenv(key, raising=False)


class ScriptedBackend(Backend):
    """Test double returning pre-scripted responses and recording requests."""

    def __init__(
        self,
        responses: list[Any],
        *,
        name: str = "scripted",
        planner_model: str = "script-planner",
        fast_model: str = "script-fast",
    ) -> None:
        self.name = name
        self.planner_model = planner_model
        self.fast_model = fast_model
        self.responses = list(responses)
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> str:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError(f"ScriptedBackend ran out of responses (request: {request.purpose})")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(request)
        return item


class FakeDriver:
    """Records live-driver calls without touching real input."""

    def __init__(self, *, name: str = "fake", fail_on: str | None = None) -> None:
        self.name = name
        self.fail_on = fail_on
        self.calls: list[tuple[Any, ...]] = []

    def _record(self, method: str, *args: Any) -> None:
        self.calls.append((method, *args))
        if self.fail_on == method:
            raise RuntimeError(f"simulated {method} failure")

    def move(self, x: int, y: int) -> None:
        self._record("move", x, y)

    def click(self, x: int, y: int, button: str, clicks: int) -> None:
        self._record("click", x, y, button, clicks)

    def scroll(self, x: int, y: int, direction: str, amount: int) -> None:
        self._record("scroll", x, y, direction, amount)

    def type_text(self, text: str) -> None:
        self._record("type", text)

    def press_key(self, combo: str) -> None:
        self._record("key", combo)


class FakeKillSwitch:
    """Kill switch double returning a scripted sequence of poll results."""

    def __init__(self, poll_results: list[bool] | None = None) -> None:
        self.poll_results = list(poll_results or [])
        self.calls = 0
        self.driver = "fake-kill-switch"
        self.triggered = False

    def poll(self) -> bool:
        self.calls += 1
        result = self.poll_results.pop(0) if self.poll_results else False
        if result:
            self.triggered = True
        return bool(result)


class FakeClock:
    """Deterministic clock whose sleeper advances time."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _handler_class() -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                decoded: Any = json.loads(raw.decode("utf-8")) if raw else None
            except Exception:
                decoded = raw.decode("utf-8", errors="replace")
            self.server.requests.append(  # type: ignore[attr-defined]
                {
                    "path": self.path,
                    "headers": {key.lower(): value for key, value in self.headers.items()},
                    "json": decoded,
                    "raw": raw,
                }
            )
            responses = self.server.responses  # type: ignore[attr-defined]
            if responses:
                status, payload = responses.pop(0)
            else:
                status, payload = 200, {}
            if isinstance(payload, (bytes, bytearray)):
                body = bytes(payload)
            elif isinstance(payload, str):
                body = payload.encode("utf-8")
            else:
                body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

    return Handler


@pytest.fixture
def http_server():
    """Local threaded HTTP server; queue (status, payload) on ``.responses``."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_class())
    server.requests = []  # type: ignore[attr-defined]
    server.responses = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def server_base(http_server: Any) -> str:
    return f"http://127.0.0.1:{http_server.server_port}"
