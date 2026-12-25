"""Backend protocol shared by all model providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from ..screen import ScreenFrame


@dataclass
class ChatRequest:
    """A provider-agnostic model request.

    ``purpose`` is ``"plan"``, ``"decide"``, or ``"repair"`` for structured
    calls. HTTP backends treat it as metadata; the mock backend uses it (plus
    ``context``) to produce deterministic responses.
    """

    system: str
    user: str
    model: str
    purpose: str = "generic"
    image: Optional[ScreenFrame] = None
    context: dict[str, Any] = field(default_factory=dict)
    max_tokens: int = 1024


class Backend(ABC):
    """Minimal interface every model backend implements."""

    name: str = "backend"
    planner_model: str = ""
    fast_model: str = ""

    @abstractmethod
    def complete(self, request: ChatRequest) -> str:
        """Return the model's raw text response."""

    def describe(self) -> dict[str, str]:
        return {
            "name": self.name,
            "planner_model": self.planner_model,
            "fast_model": self.fast_model,
        }
