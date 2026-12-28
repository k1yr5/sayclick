"""Action schema, normalized-coordinate validation, and descriptions."""

from __future__ import annotations

import pytest

from sayclick.actions import (
    EXECUTABLE_ACTIONS,
    FASTPATH_ACTIONS,
    MAX_FRAME_DIMENSION,
    PLAN_HINT_ACTIONS,
    Action,
    _shorten,
    describe_action,
    parse_action,
    resolve_pixel,
)
from sayclick.errors import ActionValidationError, SchemaError


def test_fastpath_actions_are_required_set_plus_done() -> None:
    assert FASTPATH_ACTIONS == ("move", "click", "scroll", "wait", "type", "key", "done")
    assert EXECUTABLE_ACTIONS == PLAN_HINT_ACTIONS
    assert "done" not in EXECUTABLE_ACTIONS


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"action": "move", "x": 0.42, "y": 0.36}, {"action": "move", "x": 0.42, "y": 0.36}),
        (
            {"action": "click", "x": 0.42, "y": 0.36},
            {"action": "click", "x": 0.42, "y": 0.36, "button": "left", "clicks": 1},
        ),
        (
            {"action": "click", "x": 1, "y": 0, "button": "RIGHT", "clicks": 2},
            {"action": "click", "x": 1.0, "y": 0.0, "button": "right", "clicks": 2},
        ),
        (
            {"action": "scroll", "x": 0.55, "y": 0.62, "direction": "Down", "amount": 3},
            {"action": "scroll", "x": 0.55, "y": 0.62, "direction": "down", "amount": 3},
        ),
        ({"action": "wait", "seconds": 0.05}, {"action": "wait", "seconds": 0.05}),
        ({"action": "type", "text": "hello world"}, {"action": "type", "text": "hello world"}),
        ({"action": "key", "key": "ctrl+l"}, {"action": "key", "key": "ctrl+l"}),
    ],
)
def test_parse_action_roundtrip(data: dict, expected: dict) -> None:
    action = parse_action(data)
    assert action.spec_dict() == expected
    assert action.to_dict() == expected
    assert isinstance(action, Action)


def test_parse_action_normalizes_action_name_and_ignores_extra_keys() -> None:
    action = parse_action(
        {"action": " Click ", "x": 0.5, "y": 0.5, "confidence": 0.9, "note": "ignored"}
    )
    assert action.kind == "click"
    assert action.button == "left"
    assert action.clicks == 1


def test_parse_action_reason_and_step_complete_metadata() -> None:
    action = parse_action(
        {"action": "move", "x": 0.1, "y": 0.2, "reason": "  go   there ", "step_complete": True},
        require_reason=True,
    )
    assert action.reason == "go there"
    assert action.step_complete is True
    assert action.to_dict()["reason"] == "go there"
    assert action.to_dict()["step_complete"] is True
    assert "reason" not in action.spec_dict()

    # require_reason=False tolerates no reason
    plain = parse_action({"action": "wait", "seconds": 1})
    assert plain.reason == ""
    assert plain.step_complete is False
    assert "reason" not in plain.to_dict()


def test_done_action_validation() -> None:
    done = parse_action({"action": "done", "reason": "Goal is visible."}, require_reason=True)
    assert done.kind == "done"
    assert done.reason == "Goal is visible."
    assert done.step_complete is False
    assert done.to_dict() == {"action": "done", "reason": "Goal is visible."}

    # step_complete is forced to False for done
    done2 = parse_action({"action": "done", "reason": "ok", "step_complete": True}, require_reason=True)
    assert done2.step_complete is False

    with pytest.raises(ActionValidationError, match="must be one of"):
        parse_action({"action": "done"}, allowed_actions=EXECUTABLE_ACTIONS)


@pytest.mark.parametrize(
    ("data", "match"),
    [
        ({"action": "move", "y": 0.5}, "requires normalized coordinate 'x'"),
        ({"action": "move", "x": True, "y": 0.5}, "must be a finite number"),
        ({"action": "move", "x": "0.5", "y": 0.5}, "must be a finite number"),
        ({"action": "move", "x": float("nan"), "y": 0.5}, "must be a finite number"),
        ({"action": "move", "x": float("inf"), "y": 0.5}, "must be a finite number"),
        ({"action": "click", "x": -0.01, "y": 0.5}, "outside normalized bounds"),
        ({"action": "scroll", "x": 0.5, "y": 1.01}, "outside normalized bounds"),
        ({"action": "click", "x": 0.5, "y": 0.5, "button": "back"}, "button must be one of"),
        ({"action": "click", "x": 0.5, "y": 0.5, "button": 1}, "button must be one of"),
        ({"action": "click", "x": 0.5, "y": 0.5, "clicks": 0}, "clicks must be an integer"),
        ({"action": "click", "x": 0.5, "y": 0.5, "clicks": 4}, "clicks must be an integer"),
        ({"action": "click", "x": 0.5, "y": 0.5, "clicks": 1.5}, "clicks must be an integer"),
        ({"action": "click", "x": 0.5, "y": 0.5, "clicks": True}, "clicks must be an integer"),
        ({"action": "scroll", "x": 0.5, "y": 0.5, "amount": 1}, "direction is required"),
        ({"action": "scroll", "x": 0.5, "y": 0.5, "direction": "left", "amount": 1}, "direction must be"),
        ({"action": "scroll", "x": 0.5, "y": 0.5, "direction": "up", "amount": 0}, "amount must be an integer"),
        ({"action": "scroll", "x": 0.5, "y": 0.5, "direction": "up", "amount": 21}, "amount must be an integer"),
        ({"action": "wait", "seconds": 0.01}, "seconds must be a number"),
        ({"action": "wait", "seconds": 31}, "seconds must be a number"),
        ({"action": "wait", "seconds": "1"}, "seconds must be a number"),
        ({"action": "wait", "seconds": True}, "seconds must be a number"),
        ({"action": "type", "text": ""}, "non-empty string"),
        ({"action": "type", "text": "x" * 2001}, "at most 2000"),
        ({"action": "type", "text": 5}, "non-empty string"),
        ({"action": "key", "key": "  "}, "non-empty string"),
        ({"action": "key", "key": "ctrl+\n"}, "control characters"),
        ({"action": "key", "key": "k" * 65}, "at most 64"),
        ({"action": "fly", "x": 0.5, "y": 0.5}, "action must be one of"),
        ({"x": 0.5, "y": 0.5}, "'action' is required"),
        ({"action": 3}, "'action' is required"),
    ],
)
def test_parse_action_rejects_bad_input(data: dict, match: str) -> None:
    with pytest.raises(ActionValidationError, match=match):
        parse_action(data)


def test_parse_action_rejects_non_object() -> None:
    for bad in (None, "move", 3, ["move"], []):
        with pytest.raises(ActionValidationError, match="must be a JSON object"):
            parse_action(bad)


def test_parse_action_rejects_oversized_integer_that_cannot_become_a_finite_float() -> None:
    huge = 10**400
    with pytest.raises(ActionValidationError, match=r"move\.x must be a finite number"):
        parse_action({"action": "move", "x": huge, "y": 0.5})
    with pytest.raises(ActionValidationError, match=r"wait\.seconds must be a number"):
        parse_action({"action": "wait", "seconds": huge})


@pytest.mark.parametrize(
    ("data", "match"),
    [
        ({"action": "move", "x": 0.1, "y": 0.2}, "'reason' is required"),
        ({"action": "move", "x": 0.1, "y": 0.2, "reason": "   "}, "must not be empty"),
        ({"action": "move", "x": 0.1, "y": 0.2, "reason": 7}, "'reason' must be a string"),
        ({"action": "move", "x": 0.1, "y": 0.2, "reason": "r" * 501}, "at most 500"),
        ({"action": "move", "x": 0.1, "y": 0.2, "reason": "ok", "step_complete": "yes"}, "must be true or false"),
    ],
)
def test_reason_and_step_complete_validation(data: dict, match: str) -> None:
    with pytest.raises(ActionValidationError, match=match):
        parse_action(data, require_reason=True)


def test_parse_action_preserves_type_whitespace_but_trims_key_names() -> None:
    # Typing spaces/newlines is meaningful text, so only the empty string is rejected.
    typed = parse_action({"action": "type", "text": " \t\n "})
    assert typed.text == " \t\n "
    multiline = parse_action({"action": "type", "text": "  line one\nline two  "})
    assert multiline.text == "  line one\nline two  "
    # Key names, by contrast, ignore surrounding spaces because they are tokens.
    key = parse_action({"action": "key", "key": "  ctrl+shift+t  "})
    assert key.key == "ctrl+shift+t"

def test_parse_action_boundaries_are_inclusive() -> None:
    low = parse_action({"action": "click", "x": 0.0, "y": 0.0, "clicks": 1})
    high = parse_action({"action": "click", "x": 1.0, "y": 1.0, "clicks": 3})
    wait_low = parse_action({"action": "wait", "seconds": 0.05})
    wait_high = parse_action({"action": "wait", "seconds": 30})
    assert (low.x, low.y) == (0.0, 0.0)
    assert (high.x, high.y) == (1.0, 1.0)
    assert wait_low.seconds == 0.05 and wait_high.seconds == 30.0
    assert parse_action({"action": "scroll", "x": 0, "y": 0, "direction": "up", "amount": 20}).amount == 20
    assert parse_action({"action": "key", "key": "ctrl+shift+t"}).key == "ctrl+shift+t"


def test_validation_error_is_schema_error() -> None:
    assert issubclass(ActionValidationError, SchemaError)
    with pytest.raises(SchemaError):
        parse_action({"action": "move", "x": 2, "y": 0})


@pytest.mark.parametrize(
    ("action", "width", "height", "expected"),
    [
        (Action(kind="move", x=0.0, y=0.0), 1280, 720, (0, 0)),
        (Action(kind="move", x=1.0, y=1.0), 1280, 720, (1279, 719)),
        (Action(kind="click", x=0.42, y=0.36), 1280, 720, (537, 259)),
        (Action(kind="move", x=0.42, y=0.36), 960, 540, (403, 194)),
        (Action(kind="scroll", x=0.55, y=0.62, direction="down", amount=3), 960, 540, (527, 334)),
        (Action(kind="click", x=0.5, y=0.5), 1, 1, (0, 0)),
        (Action(kind="click", x=0.5, y=0.5), 2, 2, (1, 1)),
        (Action(kind="wait", seconds=1), 1280, 720, None),
        (Action(kind="type", text="hi"), 1280, 720, None),
        (Action(kind="key", key="enter"), 1280, 720, None),
        (Action(kind="done"), 1280, 720, None),
    ],
)
def test_resolve_pixel(action: Action, width: int, height: int, expected) -> None:
    assert resolve_pixel(action, width, height) == expected


@pytest.mark.parametrize(
    ("action", "width", "height", "match"),
    [
        (Action(kind="move", x=0.5, y=0.5), 0, 720, "width must be a positive integer"),
        (Action(kind="move", x=0.5, y=0.5), 1280, -1, "height must be a positive integer"),
        (Action(kind="move", x=0.5, y=0.5), True, 720, "width must be a positive integer"),
        (Action(kind="move", x=0.5, y=0.5), "1280", 720, "width must be a positive integer"),
        (Action(kind="move", x=1.2, y=0.5), 1280, 720, "outside normalized bounds"),
        (Action(kind="click", x=-0.1, y=0.5), 1280, 720, "outside normalized bounds"),
        (Action(kind="move", x=None, y=0.5), 1280, 720, "has no coordinates"),
        (Action(kind="move", x=float("nan"), y=0.5), 1280, 720, "must be finite numbers"),
        (Action(kind="click", x=0.5, y=float("inf")), 1280, 720, "must be finite numbers"),
        (Action(kind="move", x=0.5, y=float("-inf")), 1280, 720, "must be finite numbers"),
        (Action(kind="move", x="0.5", y=0.5), 1280, 720, "must be finite numbers"),
    ],
)
def test_resolve_pixel_rejects_invalid(action: Action, width, height, match: str) -> None:
    with pytest.raises(ActionValidationError, match=match):
        resolve_pixel(action, width, height)


def test_describe_action_falls_back_to_raw_kind_for_unknown_actions() -> None:
    # resolve_pixel already returned None for non-geometric kinds; the text
    # form should stay harmless if a hand-built Action carries an unknown kind.
    assert describe_action(Action(kind="bogus", x=0.5, y=0.5)) == "bogus"


def test_describe_action_outputs() -> None:
    assert (
        describe_action(Action(kind="move", x=0.42, y=0.36), (403, 194))
        == "move pointer to (0.42, 0.36) -> pixel (403, 194)"
    )
    assert (
        describe_action(Action(kind="click", x=0.42, y=0.36, button="left", clicks=1), (403, 194))
        == "click left at (0.42, 0.36) -> pixel (403, 194)"
    )
    assert (
        describe_action(Action(kind="click", x=0.5, y=0.5, button="right", clicks=2), (10, 20))
        == "click right x2 at (0.5, 0.5) -> pixel (10, 20)"
    )
    assert (
        describe_action(
            Action(kind="scroll", x=0.55, y=0.62, direction="down", amount=3), (527, 334)
        )
        == "scroll down 3 at (0.55, 0.62) -> pixel (527, 334)"
    )
    assert describe_action(Action(kind="wait", seconds=0.5)) == "wait 0.5s"
    assert describe_action(Action(kind="type", text="hello")) == 'type "hello"'
    assert describe_action(Action(kind="key", key="ctrl+l")) == "press ctrl+l"
    assert describe_action(Action(kind="done")) == "finish (done)"
    long_type = describe_action(Action(kind="type", text="a" * 100))
    assert long_type.endswith('..."')
    assert "\n" not in long_type


def test_describe_action_omits_pixel_suffix_when_pixel_is_none() -> None:
    # Geometric actions can be described before a pixel is resolved; no arrow.
    assert describe_action(Action(kind="move", x=0.42, y=0.36)) == "move pointer to (0.42, 0.36)"
    assert describe_action(Action(kind="click", x=0.5, y=0.5)) == "click left at (0.5, 0.5)"
    assert (
        describe_action(Action(kind="scroll", x=0.55, y=0.62, direction="down", amount=3))
        == "scroll down 3 at (0.55, 0.62)"
    )


def test_describe_action_formats_negative_zero_and_whole_numbers() -> None:
    # -0.0 and 1.0 are valid normalized coordinates and should print as 0 and 1.
    assert describe_action(Action(kind="move", x=-0.0, y=1.0), (0, 719)) == (
        "move pointer to (0, 1) -> pixel (0, 719)"
    )
    assert describe_action(Action(kind="wait", seconds=2.0)) == "wait 2s"

@pytest.mark.parametrize(
    ("data", "match"),
    [
        ({"action": "key", "key": "ctrl+\x7f", "reason": "hotkey"}, "control characters"),
        ({"action": "key", "key": "ctrl+\x00", "reason": "hotkey"}, "control characters"),
        ({"action": "type", "text": "bad \ud800 text", "reason": "typing"}, "invalid Unicode surrogate"),
        ({"action": "key", "key": "ctrl+\udfff", "reason": "hotkey"}, "invalid Unicode surrogate"),
        ({"action": "move", "x": 0.5, "y": 0.5, "reason": "oops \ud800"}, "invalid Unicode surrogate"),
        ({"action": "wait", "seconds": float("nan"), "reason": "pause"}, "seconds must be a number"),
        ({"action": "wait", "seconds": float("inf"), "reason": "pause"}, "seconds must be a number"),
    ],
)
def test_parse_action_rejects_control_and_non_finite_values(data: dict, match: str) -> None:
    # DEL (0x7f) and NUL are control characters, lone surrogates cannot be typed or recorded,
    # and non-finite wait durations must never reach the executor.
    with pytest.raises(ActionValidationError, match=match):
        parse_action(data, require_reason=True)


def test_describe_action_truncates_type_text_on_an_escape_boundary() -> None:
    # Non-ASCII text is JSON-escaped in the preview; a cut inside a \uXXXX
    # escape used to print as 'type "\u00e9...\u..."', i.e. broken output.
    accented = describe_action(Action(kind="type", text="é" * 40))
    assert accented == 'type "' + "\\u00e9" * 9 + '..."'
    # The cut falls exactly where a whole escape would start: drop it rather
    # than leave its leading backslash dangling.
    near_boundary = describe_action(Action(kind="type", text="a" * 55 + "é"))
    assert near_boundary == 'type "' + "a" * 55 + '..."'
    quoted = describe_action(Action(kind="type", text="a" * 55 + '"'))
    assert quoted == 'type "' + "a" * 55 + '\\""'
    assert describe_action(Action(kind="type", text="é")) == 'type "\\u00e9"'

def test_describe_action_preview_never_exceeds_the_shorten_limit() -> None:
    # The closing quote plus ellipsis is four characters, so a plain ASCII
    # preview used to come out one character over the 60-character budget.
    long_type = describe_action(Action(kind="type", text="a" * 100))
    assert long_type == 'type "' + "a" * 55 + '..."'
    assert len(_shorten("a" * 100, 60)) == 60

    assert _shorten("abcdef", 4) == '..."'
    assert _shorten("abcdef", 3) == "..."
    assert _shorten("abcdef", 1) == "."
    assert _shorten("abcdef", 0) == ""
    assert _shorten("abcdef", -5) == ""
    assert _shorten("é" * 5, 4) == '..."'


def test_resolve_pixel_enforces_the_maximum_frame_dimension_and_accepts_the_boundary() -> None:
    action = Action(kind="move", x=1.0, y=1.0)

    assert resolve_pixel(action, MAX_FRAME_DIMENSION, MAX_FRAME_DIMENSION) == (
        MAX_FRAME_DIMENSION - 1,
        MAX_FRAME_DIMENSION - 1,
    )
    with pytest.raises(ActionValidationError, match="frame width is too large"):
        resolve_pixel(action, MAX_FRAME_DIMENSION + 1, 720)
    with pytest.raises(ActionValidationError, match="frame height is too large"):
        resolve_pixel(action, 1280, MAX_FRAME_DIMENSION + 1)


def test_key_length_limit_applies_after_surrounding_whitespace_is_trimmed() -> None:
    # The reported key is the trimmed one, so padding around a 64-char combo
    # must not push it over the limit; 65 real chars are still rejected.
    padded = parse_action({"action": "key", "key": "   " + "k" * 64 + "  "})
    assert padded.key == "k" * 64

    with pytest.raises(ActionValidationError, match="key.key must be at most 64 characters"):
        parse_action({"action": "key", "key": "  " + "k" * 65 + "  "})


def test_parse_action_trims_surrounding_whitespace_on_button_and_direction() -> None:
    click = parse_action(
        {"action": "click", "x": 0.5, "y": 0.5, "button": "  Right\t", "clicks": 2}
    )
    assert click.button == "right"
    assert click.clicks == 2

    scroll = parse_action(
        {"action": "scroll", "x": 0.25, "y": 0.75, "direction": " \nUp  ", "amount": 4}
    )
    assert scroll.direction == "up"
    assert scroll.amount == 4

    with pytest.raises(ActionValidationError, match="button must be one of"):
        parse_action({"action": "click", "x": 0.5, "y": 0.5, "button": " \t "})
    with pytest.raises(ActionValidationError, match="direction must be"):
        parse_action(
            {"action": "scroll", "x": 0.5, "y": 0.5, "direction": "  ", "amount": 1}
        )


def test_parse_action_treats_explicit_null_metadata_as_absent() -> None:
    action = parse_action(
        {"action": "wait", "seconds": 1, "reason": None, "step_complete": None}
    )
    assert action.reason == ""
    assert action.step_complete is False
    assert action.to_dict() == {"action": "wait", "seconds": 1.0}

    with pytest.raises(ActionValidationError, match="'reason' is required"):
        parse_action(
            {"action": "wait", "seconds": 1, "reason": None}, require_reason=True
        )


def test_parse_action_accepts_exact_text_and_reason_length_limits() -> None:
    typed = parse_action({"action": "type", "text": "t" * 2000})
    assert len(typed.text or "") == 2000

    reason = parse_action(
        {"action": "wait", "seconds": 1, "reason": "r" * 500}, require_reason=True
    )
    assert len(reason.reason) == 500

    spaced = parse_action(
        {"action": "wait", "seconds": 1, "reason": "  " + "r" * 500 + "  "},
        require_reason=True,
    )
    assert spaced.reason == "r" * 500
