"""Boundary tests for parsing._clip when the requested limit is very small."""

from __future__ import annotations

import pytest

from sayclick.parsing import _clip, _preview

@pytest.mark.parametrize("limit", [-5, 0])
def test_clip_non_positive_limit_returns_empty_string(limit: int) -> None:
    assert _clip("hello world", limit) == ""

@pytest.mark.parametrize(("limit", "expected"), [(1, "a"), (2, "ab"), (3, "abc")])
def test_clip_tiny_limit_never_exceeds_the_limit(limit: int, expected: str) -> None:
    clipped = _clip("abcdef", limit)
    assert clipped == expected
    assert len(clipped) <= limit

def test_clip_limit_of_three_returns_the_whole_short_text() -> None:
    assert _clip("abc", 3) == "abc"

def test_clip_limit_of_four_still_uses_an_ellipsis() -> None:
    assert _clip("abcdef", 4) == "a..."

def test_preview_with_tiny_limit_stays_within_the_limit() -> None:
    assert _preview("alpha   beta", 2) == "al"
    assert len(_preview("alpha   beta", 2)) == 2
