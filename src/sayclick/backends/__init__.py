"""Backend factory."""

from __future__ import annotations

from ..config import Config, missing_key_hint, validate_backend
from ..errors import BackendAuthError
from .anthropic import AnthropicBackend
from .base import Backend, ChatRequest
from .mock import MockBackend
from .ollama import OllamaBackend
from .openai_compat import OpenAICompatBackend

__all__ = [
    "Backend",
    "ChatRequest",
    "MockBackend",
    "OpenAICompatBackend",
    "AnthropicBackend",
    "OllamaBackend",
    "create_backend",
]


def create_backend(config: Config) -> Backend:
    """Build the backend selected by ``config.backend``.

    Missing credentials for a remote backend fail fast with a clean
    ``BackendAuthError`` before any trace is created or screen is captured.
    """

    backend = validate_backend(config.backend)
    planner_model = config.planner_model_for(backend)
    fast_model = config.fast_model_for(backend)

    if backend == "mock":
        return MockBackend(planner_model=planner_model, fast_model=fast_model)

    if config.requires_api_key(backend) and not config.api_key:
        raise BackendAuthError(missing_key_hint(backend))

    common = {
        "planner_model": planner_model,
        "fast_model": fast_model,
        "base_url": config.base_url_for(backend),
        "timeout_s": float(config.request_timeout_s),
        "max_retries": int(config.max_retries),
    }

    if backend == "openai":
        return OpenAICompatBackend(name="openai", api_key=config.api_key, **common)
    if backend == "anthropic":
        return AnthropicBackend(api_key=config.api_key, **common)
    if backend == "ollama":
        return OllamaBackend(api_key=config.api_key, **common)
    raise BackendAuthError(f"unsupported backend {backend!r}")  # pragma: no cover
