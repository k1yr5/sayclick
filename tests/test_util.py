"""Tests for shared util helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sayclick.util import contains_surrogate, utc_now_iso


def test_contains_surrogate_detects_lone_utf16_surrogates() -> None:
    assert contains_surrogate("\ud800") is True
    assert contains_surrogate("prefix\udfff suffix") is True
    assert contains_surrogate("") is False
    assert contains_surrogate("plain ascii") is False
    assert contains_surrogate("emoji \U0001f680 and unicode \u00e9") is False


def test_contains_surrogate_allows_valid_code_points_next_to_surrogate_range() -> None:
    assert contains_surrogate("\ud7ff") is False
    assert contains_surrogate("\ue000") is False
    assert contains_surrogate("before\ud7ff\ue000after") is False


def test_contains_surrogate_still_flags_paired_surrogate_code_units() -> None:
    # CPython's UTF-8 codec rejects every surrogate code unit, including a
    # high+low pair kept unmerged in the string, so these still cannot be
    # written to UTF-8 outputs and must be flagged just like lone surrogates.
    assert contains_surrogate("\ud83d\ude80") is True
    assert contains_surrogate("\ud83d\ude80\udc00") is True
    pair = "\ud83d\ude80"
    assert pair.encode("utf-16-le", "surrogatepass").decode("utf-16-le") == "\U0001f680"
    assert contains_surrogate("\U0001f680") is False


def test_utc_now_iso_is_parseable_utc_with_millisecond_utc_designator() -> None:
    stamp = utc_now_iso()
    assert stamp.endswith("Z")
    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    assert abs((datetime.now(timezone.utc) - parsed).total_seconds()) < 5


def test_utc_now_iso_uses_exactly_three_fractional_digits_before_z() -> None:
    stamp = utc_now_iso()
    assert len(stamp) == 24
    assert stamp[4] == "-" and stamp[7] == "-" and stamp[10] == "T"
    assert stamp[13] == ":" and stamp[16] == ":"
    assert stamp[19] == "." and stamp[23] == "Z"
    assert stamp[20:23].isdigit()
