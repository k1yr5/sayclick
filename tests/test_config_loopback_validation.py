"""Regression tests: loopback detection must reject non-HTTP and bad-port URLs."""

from __future__ import annotations

import pytest

from sayclick.config import is_loopback_url


@pytest.mark.parametrize(
    "url",
    [
        "ftp://localhost/v1",
        "file://127.0.0.1/etc/hosts",
        "gopher://[::1]:70/",
        "//localhost:11434/v1",
        "localhost:11434",
        "http://localhost:notaport/v1",
        "https://127.0.0.1:70000/v1",
        "http://[::1]:0/v1",
    ],
)
def test_loopback_rejects_non_http_schemes_and_invalid_ports(url: str) -> None:
    assert is_loopback_url(url) is False


@pytest.mark.parametrize(
    "url",
    [
        "HTTP://LOCALHOST/v1",
        "https://127.0.0.1/v1",
        "http://[::1]:65535/v1",
        "http://localhost:1/v1",
    ],
)
def test_loopback_accepts_http_schemes_and_valid_ports(url: str) -> None:
    assert is_loopback_url(url) is True
