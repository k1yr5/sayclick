"""Coverage for key-token to Windows virtual-key mapping in the executor."""

from __future__ import annotations

import pytest

from sayclick.errors import ExecutorError
from sayclick.executor import _token_to_vk
from sayclick.hotkeys import WINDOWS_VK

@pytest.mark.parametrize(
    ("token", "vk"),
    [
        ("f1", 0x70),
        ("f12", 0x7B),
        ("f13", 0x7C),
        ("f24", 0x87),
        ("win", 0x5B),
        ("tab", 0x09),
        ("space", 0x20),
        ("backspace", 0x08),
        ("capslock", 0x14),
        ("printscreen", 0x2C),
        ("pageup", 0x21),
        ("pagedown", 0x22),
        ("up", 0x26),
        ("down", 0x28),
        ("left", 0x25),
        ("right", 0x27),
    ],
)
def test_named_keys_cover_function_editing_and_arrow_keys(token: str, vk: int) -> None:
    assert _token_to_vk(token) == vk

@pytest.mark.parametrize("token", sorted(WINDOWS_VK))
def test_every_kill_switch_key_is_a_valid_virtual_key_token(token: str) -> None:
    assert _token_to_vk(token) == WINDOWS_VK[token]

@pytest.mark.parametrize(
    ("token", "vk"),
    [
        ("-", 0xBD),
        ("=", 0xBB),
        (",", 0xBC),
        (".", 0xBE),
        ("/", 0xBF),
        (";", 0xBA),
        ("'", 0xDE),
        ("[", 0xDB),
        ("\\", 0xDC),
        ("]", 0xDD),
        ("`", 0xC0),
    ],
)
def test_punctuation_keys_map_to_their_oem_virtual_keys(token: str, vk: int) -> None:
    assert _token_to_vk(token) == vk

@pytest.mark.parametrize("token", ["\u00e9", "\u4e2d", "ab", "nope", "f25", "f0", "spacebar"])
def test_unsupported_tokens_are_rejected(token: str) -> None:
    with pytest.raises(ExecutorError, match="unsupported key"):
        _token_to_vk(token)
