"""Tests for the user-facing exception hierarchy in sayclick.errors."""

from __future__ import annotations

import inspect

import pytest

from sayclick import errors as errors_module
from sayclick.errors import (
    ActionValidationError,
    BackendAuthError,
    BackendError,
    ModelFormatError,
    SayClickError,
    SchemaError,
)


def _error_classes() -> list[type[Exception]]:
    return [
        obj
        for _, obj in inspect.getmembers(errors_module, inspect.isclass)
        if issubclass(obj, Exception) and obj.__module__ == errors_module.__name__
    ]


def test_every_error_class_is_a_say_click_error_with_exit_code_two() -> None:
    classes = _error_classes()
    assert len(classes) >= 10
    for cls in classes:
        assert issubclass(cls, SayClickError), cls.__name__
        assert cls.exit_code == 2, cls.__name__


def test_subclass_hierarchy_for_repair_and_auth_errors() -> None:
    assert issubclass(BackendAuthError, BackendError)
    assert issubclass(ActionValidationError, SchemaError)
    assert issubclass(BackendError, SayClickError)
    assert issubclass(SchemaError, SayClickError)


def test_model_format_error_keeps_raw_output_and_defaults_to_empty_string() -> None:
    bare = ModelFormatError("planner gave up")
    assert str(bare) == "planner gave up"
    assert bare.raw_output == ""

    detailed = ModelFormatError("planner gave up", raw_output="{not json")
    assert detailed.raw_output == "{not json"
    assert detailed.exit_code == 2


def test_every_error_class_is_instantiable_and_caught_as_base_with_message() -> None:
    for cls in _error_classes():
        with pytest.raises(SayClickError) as exc_info:
            raise cls("boom")
        assert str(exc_info.value) == "boom", cls.__name__
        assert exc_info.value.exit_code == 2, cls.__name__


def test_catching_the_base_class_also_catches_subclasses() -> None:
    with pytest.raises(SayClickError):
        raise ModelFormatError("bad json", raw_output="")
