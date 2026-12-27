"""Tests for the shared backend description helper."""

from __future__ import annotations

from sayclick.backends.base import Backend, ChatRequest


class _StubBackend(Backend):
    name = "stub"
    planner_model = "stub-planner"
    fast_model = "stub-fast"

    def complete(self, request: ChatRequest) -> str:
        return ""


class _DefaultBackend(Backend):
    def complete(self, request: ChatRequest) -> str:
        return ""


def test_describe_reports_configured_models_under_stable_keys() -> None:
    assert _StubBackend().describe() == {
        "name": "stub",
        "planner_model": "stub-planner",
        "fast_model": "stub-fast",
    }


def test_describe_uses_base_defaults_for_a_minimal_backend() -> None:
    assert _DefaultBackend().describe() == {
        "name": "backend",
        "planner_model": "",
        "fast_model": "",
    }
