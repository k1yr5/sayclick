"""sayclick - "Say it. It clicks." A voice + screen computer-use agent."""

from ._version import __version__
from .agent import Agent, RunResult
from .config import Config, load_config
from .executor import ActionExecutor

__all__ = ["Agent", "RunResult", "Config", "load_config", "ActionExecutor", "__version__"]
