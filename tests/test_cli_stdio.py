"""Stdio setup: tolerate missing or failing stream reconfiguration."""

from __future__ import annotations

import pytest

from sayclick import cli

EXPECTED = {"encoding": "utf-8", "errors": "backslashreplace"}

class RecordingStream:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def reconfigure(self, **kwargs: str) -> None:
        self.calls.append(kwargs)

@pytest.mark.parametrize("bad_stream", [None, object()])
def test_configure_stdio_skips_streams_without_reconfigure(
    monkeypatch: pytest.MonkeyPatch, bad_stream: object
) -> None:
    err = RecordingStream()
    monkeypatch.setattr(cli.sys, "stdout", bad_stream)
    monkeypatch.setattr(cli.sys, "stderr", err)
    cli._configure_stdio()
    assert err.calls == [EXPECTED]

@pytest.mark.parametrize("exc", [AttributeError("gone"), OSError("detached"), ValueError("closed")])
def test_configure_stdio_swallows_reconfigure_errors_and_still_fixes_stderr(
    monkeypatch: pytest.MonkeyPatch, exc: Exception
) -> None:
    class ExplodingStream:
        def __init__(self) -> None:
            self.calls = 0

        def reconfigure(self, **kwargs: str) -> None:
            self.calls += 1
            raise exc

    out = ExplodingStream()
    err = RecordingStream()
    monkeypatch.setattr(cli.sys, "stdout", out)
    monkeypatch.setattr(cli.sys, "stderr", err)

    cli._configure_stdio()

    assert out.calls == 1
    assert err.calls == [EXPECTED]
