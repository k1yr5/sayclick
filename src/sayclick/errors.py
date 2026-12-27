"""Exception hierarchy for sayclick.

Every expected, user-facing failure derives from :class:`SayClickError` so the
CLI can print a one-line error instead of a traceback.
"""

from __future__ import annotations


class SayClickError(Exception):
    """Base class for expected, cleanly reportable errors."""

    exit_code = 2


class ConfigError(SayClickError):
    """Invalid or unreadable configuration."""


class BackendError(SayClickError):
    """A model backend could not complete a request."""


class BackendAuthError(BackendError):
    """A model backend is missing credentials or rejected them."""


class SchemaError(SayClickError):
    """A model response did not match the required JSON schema."""


class ActionValidationError(SchemaError):
    """An action is malformed or falls outside the valid screen area."""


class ModelFormatError(SayClickError):
    """A model kept returning unusable JSON even after repair attempts."""

    def __init__(self, message: str, raw_output: str = "") -> None:
        super().__init__(message)
        self.raw_output = raw_output

    def __reduce__(self) -> tuple[type[ModelFormatError], tuple[str, str]]:
        return (type(self), (str(self), self.raw_output))


class ScreenUnavailableError(SayClickError):
    """No screen frame could be captured."""


class AudioUnavailableError(SayClickError):
    """No usable audio input device is available."""


class VoiceError(SayClickError):
    """Voice capture or transcription failed."""


class MissingDependencyError(SayClickError):
    """An optional dependency needed for the requested feature is missing."""


class ExecutorError(SayClickError):
    """A live input action could not be executed."""


class KillSwitchTriggered(SayClickError):
    """The kill switch stopped execution."""


class TraceError(SayClickError):
    """A trace file is missing, unreadable, or malformed."""


class AgentError(SayClickError):
    """The agent loop could not proceed."""
