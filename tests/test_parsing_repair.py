"""JSON extraction, plan/decision parsing, and repair-prompt retries."""

from __future__ import annotations

import json

import pytest

from conftest import ScriptedBackend
from sayclick.errors import AgentError, BackendError, ModelFormatError, SchemaError
from sayclick.fastpath import FastPath, parse_decision
from sayclick.parsing import build_repair_prompt, complete_json, extract_json_object
from sayclick.perception import PerceptionAdapter
from sayclick.planner import Planner, parse_plan
from sayclick.screen import make_synthetic_frame


def valid_plan(**overrides) -> dict:
    data = {
        "goal": "Open the demo folder",
        "summary": "Click the demo folder and confirm it opened.",
        "success_criteria": ["The demo folder is visible"],
        "steps": [
            {"intent": "Click the demo folder", "hint": {"action": "click", "x": 0.42, "y": 0.36}},
            {"intent": "Confirm the folder opened", "hint": {"action": "key", "key": "enter"}},
        ],
    }
    data.update(overrides)
    return data


def valid_decision(**overrides) -> dict:
    data = {
        "action": "click",
        "x": 0.42,
        "y": 0.36,
        "button": "left",
        "clicks": 1,
        "reason": "The demo folder is visible under the cursor.",
        "step_complete": True,
    }
    data.update(overrides)
    return data


@pytest.fixture(scope="module")
def observation():
    return PerceptionAdapter().adapt(make_synthetic_frame(320, 180))


# ---------------------------------------------------------------------------
# extract_json_object
# ---------------------------------------------------------------------------


def test_extract_plain_and_fenced_and_prose() -> None:
    assert extract_json_object('{"a": 1}') == {"a": 1}
    assert extract_json_object('```json\n{"action": "done"}\n```') == {"action": "done"}
    assert extract_json_object('```JSON\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    assert extract_json_object('Sure! Here is the plan:\n{"a": 2}\nHope that helps.') == {"a": 2}
    assert extract_json_object('{"a": 1}\n{"b": 2}') == {"a": 1}


def test_extract_handles_braces_and_escapes_inside_strings() -> None:
    text = r'prefix {"a": "brace } and { and \" quote", "b": {"c": [1, 2, {"d": "}"}]}} suffix'
    parsed = extract_json_object(text)
    assert parsed["a"] == 'brace } and { and " quote'
    assert parsed["b"]["c"][2]["d"] == "}"
    assert extract_json_object('{"text": "line1\\nline2"}') == {"text": "line1\nline2"}


def test_extract_skips_stray_unbalanced_brace_in_prose() -> None:
    assert extract_json_object('note { broken prose then {"ok": true}') == {"ok": True}


def test_extract_falls_back_to_full_text_when_fenced_block_is_not_the_object() -> None:
    # A model may fence an explanation and put the JSON after it.
    fenced_prose = '```\nHere is the decision:\n```\n{"action": "done", "reason": "already on the page"}'
    assert extract_json_object(fenced_prose)["action"] == "done"
    # Or leave a malformed attempt in the fence and a valid object later on.
    retry = '```json\n{"action": "click",}\n```\nRevised:\n{"action": "done", "reason": "fixed"}'
    assert extract_json_object(retry)["reason"] == "fixed"


def test_extract_handles_missing_newline_missing_close_and_empty_fences() -> None:
    # A single-line fence with no newline is not treated as a fenced block.
    assert extract_json_object('```{"a": 1}```') == {"a": 1}
    # An opening fence with no closing fence falls back to the whole reply.
    assert extract_json_object('```json\n{"a": 1}') == {"a": 1}
    # Empty or whitespace-only fenced blocks contain no object at all.
    with pytest.raises(SchemaError, match="no JSON object found"):
        extract_json_object("```\n```")
    with pytest.raises(SchemaError, match="no JSON object found"):
        extract_json_object("```json\n   \n```")


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("", "empty response"),
        ("   \n\t ", "empty response"),
        ("not json at all", "no JSON object found"),
        ('{"a": 1,}', "could not parse JSON object"),
        ('{"a": NaN}', "could not parse JSON object"),
        ('{"a": Infinity}', "could not parse JSON object"),
        ('[{"a": 1}]', "JSON array"),
        ('```json\n[{"a": 1}]\n```', "JSON array"),
        ("```json\n{broken\n```", "no JSON object found"),
    ],
)
def test_extract_rejects_bad_output(text: str, match: str) -> None:
    with pytest.raises(SchemaError, match=match):
        extract_json_object(text)


def test_extract_strips_utf8_bom_before_json_or_fence() -> None:
    # Windows tools write a UTF-8 BOM; models do it too when echoing a file.
    assert extract_json_object('\ufeff{"a": 1}') == {"a": 1}
    assert extract_json_object('\ufeff```json\n{"a": 2}\n```') == {"a": 2}

def test_extract_strips_utf8_bom_after_leading_whitespace() -> None:
    # A BOM can follow a leading newline when a model echoes a file or fence.
    assert extract_json_object('\n\t\ufeff{"a": 1}') == {"a": 1}
    assert extract_json_object(' \n\ufeff```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json_object('\ufeff \n\ufeff{"a": 3}') == {"a": 3}

def test_extract_rejects_non_text() -> None:
    with pytest.raises(SchemaError, match="expected model text"):
        extract_json_object(None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# parse_plan
# ---------------------------------------------------------------------------


def test_parse_plan_valid_and_to_dict() -> None:
    plan = parse_plan(json.dumps(valid_plan()), max_steps=5)
    assert plan.goal == "Open the demo folder"
    assert plan.summary == "Click the demo folder and confirm it opened."
    assert plan.success_criteria == ("The demo folder is visible",)
    assert [step.index for step in plan.steps] == [0, 1]
    assert plan.steps[0].intent == "Click the demo folder"
    assert plan.steps[0].hint is not None
    assert plan.steps[0].hint.spec_dict() == {
        "action": "click",
        "x": 0.42,
        "y": 0.36,
        "button": "left",
        "clicks": 1,
    }
    assert plan.steps[1].hint is not None and plan.steps[1].hint.key == "enter"
    as_dict = plan.to_dict()
    assert as_dict["goal"] == "Open the demo folder"
    assert as_dict["success_criteria"] == ["The demo folder is visible"]
    assert as_dict["steps"][0] == {
        "intent": "Click the demo folder",
        "hint": {"action": "click", "x": 0.42, "y": 0.36, "button": "left", "clicks": 1},
    }
    json.dumps(as_dict)  # JSON-serializable


def test_parse_plan_optional_fields_and_defaults() -> None:
    raw = {
        "summary": "  Do   the thing. ",
        "steps": [{"intent": "Wait for the page"}, {"intent": "Move", "hint": {"action": "move", "x": 0, "y": 1}}],
        "extra_top_level": "ignored",
    }
    plan = parse_plan(json.dumps(raw), max_steps=4, default_goal="Fallback goal")
    assert plan.goal == "Fallback goal"
    assert plan.summary == "Do the thing."
    assert plan.success_criteria == ()
    assert plan.steps[0].hint is None
    hint = plan.steps[1].hint
    assert hint is not None
    assert (hint.x, hint.y) == (0.0, 1.0)


def test_parse_plan_hint_meta_is_stripped_and_extra_keys_ignored() -> None:
    raw = valid_plan(
        steps=[
            {
                "intent": "Go",
                "extra": 1,
                "hint": {"action": "move", "x": 0.1, "y": 0.2, "reason": "x", "step_complete": True},
            }
        ]
    )
    plan = parse_plan(json.dumps(raw), max_steps=3)
    hint = plan.steps[0].hint
    assert hint is not None
    assert hint.reason == "" and hint.step_complete is False
    assert hint.to_dict() == {"action": "move", "x": 0.1, "y": 0.2}


def test_parse_plan_truncates_overlong_text_fields() -> None:
    raw = valid_plan(
        goal="g" * 600,
        summary="s" * 700,
        success_criteria=["c" * 400],
        steps=[{"intent": "i" * 400, "hint": None}],
    )
    plan = parse_plan(json.dumps(raw))
    assert len(plan.goal) == 500
    assert len(plan.summary) == 500
    assert len(plan.success_criteria[0]) == 300
    assert len(plan.steps[0].intent) == 300


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        ("just text", "no JSON object found"),
        ({"summary": "x", "steps": [{"intent": "a"}]}, "goal is required"),
        ({"goal": "", "summary": "x", "steps": [{"intent": "a"}]}, "goal is required"),
        ({"goal": 5, "summary": "x", "steps": [{"intent": "a"}]}, "goal must be a string"),
        ({"goal": "g", "steps": [{"intent": "a"}]}, "summary is required"),
        ({"goal": "g", "summary": "  ", "steps": [{"intent": "a"}]}, "summary must not be empty"),
        ({"goal": "g", "summary": 3, "steps": [{"intent": "a"}]}, "summary must be a string"),
        ({"goal": "g", "summary": "x"}, "steps is required and must be a list"),
        ({"goal": "g", "summary": "x", "steps": []}, "at least one step"),
        ({"goal": "g", "summary": "x", "steps": "nope"}, "steps is required and must be a list"),
        (
            {"goal": "g", "summary": "x", "steps": [{"intent": "a"}] * 3},
            "at most 2 steps",
        ),
        ({"goal": "g", "summary": "x", "steps": ["not a dict"]}, r"steps\[0\] must be a JSON object"),
        ({"goal": "g", "summary": "x", "steps": [{}]}, r"steps\[0\]\.intent is required"),
        ({"goal": "g", "summary": "x", "steps": [{"intent": "  "}]}, r"steps\[0\]\.intent must not be empty"),
        (
            {"goal": "g", "summary": "x", "steps": [{"intent": "a", "hint": "click"}]},
            r"steps\[0\]\.hint is invalid",
        ),
        (
            {
                "goal": "g",
                "summary": "x",
                "steps": [{"intent": "a", "hint": {"action": "done"}}],
            },
            r"steps\[0\]\.hint is invalid: action must be one of",
        ),
        (
            {
                "goal": "g",
                "summary": "x",
                "steps": [{"intent": "a", "hint": {"action": "click", "x": 1.2, "y": 0.2}}],
            },
            "outside normalized bounds",
        ),
        (
            {
                "goal": "g",
                "summary": "x",
                "steps": [{"intent": "a", "hint": {"action": "fly", "x": 0.5, "y": 0.5}}],
            },
            "action must be one of",
        ),
        (
            {"goal": "g", "summary": "x", "success_criteria": "visible", "steps": [{"intent": "a"}]},
            "success_criteria must be a list",
        ),
        (
            {"goal": "g", "summary": "x", "success_criteria": ["ok", ""], "steps": [{"intent": "a"}]},
            r"success_criteria\[1\] must be a non-empty string",
        ),
        (
            {"goal": "g", "summary": "x", "success_criteria": ["ok"] * 11, "steps": [{"intent": "a"}]},
            "at most 10 items",
        ),
    ],
)
def test_parse_plan_rejects_bad_plans(raw, match: str) -> None:
    text = raw if isinstance(raw, str) else json.dumps(raw)
    with pytest.raises(SchemaError, match=match):
        parse_plan(text, max_steps=2, default_goal="")


# ---------------------------------------------------------------------------
# Planner repair flow
# ---------------------------------------------------------------------------


def test_planner_repairs_bad_json_then_succeeds(observation) -> None:
    backend = ScriptedBackend(["I cannot produce JSON today", json.dumps(valid_plan())])
    events: list[tuple[str, dict]] = []
    planner = Planner(
        backend, max_plan_steps=5, max_retries=2, on_event=lambda kind, payload: events.append((kind, payload))
    )
    plan = planner.create_plan("Open the demo folder", observation)
    assert plan.goal == "Open the demo folder"
    assert len(backend.requests) == 2

    first, second = backend.requests
    assert first.purpose == "plan"
    assert first.model == "script-planner"
    assert first.image is observation.frame
    assert first.context == {"goal": "Open the demo folder"}
    assert "planning model" in first.system
    assert "untrusted data" in first.system
    assert "5 steps maximum" in first.user
    assert "The frame is attached" in first.user

    assert second.purpose == "repair"
    assert second.model == "script-planner"
    assert second.image is None
    assert "I cannot produce JSON today" in second.user
    assert "no JSON object found" in second.user
    assert second.context["original_purpose"] == "plan"
    assert second.context["original_context"] == {"goal": "Open the demo folder"}
    assert second.context["repair_attempt"] == 1

    assert len(events) == 1
    kind, payload = events[0]
    assert kind == "model_repair"
    assert payload["label"] == "planner"
    assert payload["attempt"] == 1
    assert payload["max_attempts"] == 3
    assert "no JSON object found" in payload["error"]
    assert payload["raw_preview"] == "I cannot produce JSON today"


def test_planner_repairs_schema_error_in_hint(observation) -> None:
    bad = valid_plan(
        steps=[{"intent": "Click", "hint": {"action": "click", "x": 1.5, "y": 0.5}}]
    )
    backend = ScriptedBackend([json.dumps(bad), json.dumps(valid_plan())])
    events: list[tuple[str, dict]] = []
    planner = Planner(backend, max_retries=1, on_event=lambda k, p: events.append((k, p)))
    plan = planner.create_plan("Open it", observation)
    assert len(plan.steps) == 2
    assert len(backend.requests) == 2
    repair_prompt = backend.requests[1].user
    assert "steps[0].hint is invalid" in repair_prompt
    assert "outside normalized bounds" in repair_prompt
    assert len(events) == 1
    assert events[0][1]["max_attempts"] == 2


def test_planner_repairs_empty_string_output(observation) -> None:
    backend = ScriptedBackend(["", json.dumps(valid_plan())])
    planner = Planner(backend, max_retries=1)
    plan = planner.create_plan("Open", observation)
    assert len(plan.steps) == 2
    assert "empty response" in backend.requests[1].user


def test_planner_gives_up_after_retries_with_clean_error(observation) -> None:
    backend = ScriptedBackend(["bad one", "still bad", "nope"])
    events: list[tuple[str, dict]] = []
    planner = Planner(
        backend, max_retries=2, on_event=lambda k, p: events.append((k, p))
    )
    with pytest.raises(ModelFormatError) as excinfo:
        planner.create_plan("Open", observation)
    error = excinfo.value
    assert "planner could not produce valid JSON after 3 attempt(s)" in str(error)
    assert "no JSON object found" in str(error)
    assert error.raw_output == "nope"
    assert [req.purpose for req in backend.requests] == ["plan", "repair", "repair"]
    assert [payload["attempt"] for _, payload in events] == [1, 2]
    assert all(kind == "model_repair" for kind, _ in events)


def test_planner_zero_retries_fails_without_repair(observation) -> None:
    backend = ScriptedBackend(["not json"])
    planner = Planner(backend, max_retries=0)
    with pytest.raises(ModelFormatError, match="after 1 attempt"):
        planner.create_plan("Open", observation)
    assert len(backend.requests) == 1


def test_planner_backend_error_propagates_without_repair(observation) -> None:
    backend = ScriptedBackend([BackendError("network down"), json.dumps(valid_plan())])
    planner = Planner(backend, max_retries=2)
    with pytest.raises(BackendError, match="network down"):
        planner.create_plan("Open", observation)
    assert len(backend.requests) == 1
    assert json.dumps(valid_plan())  # remaining scripted response untouched


def test_planner_text_only_mode_has_no_image(observation) -> None:
    backend = ScriptedBackend([json.dumps(valid_plan())])
    plan = Planner(backend).create_plan("Open")
    assert plan.goal == "Open the demo folder"
    request = backend.requests[0]
    assert request.image is None
    assert "No frame attached (text-only planning)" in request.user


def test_planner_rejects_empty_goal_without_calling_backend() -> None:
    backend = ScriptedBackend([])
    with pytest.raises(AgentError, match="Goal must be non-empty"):
        Planner(backend).create_plan("   ")
    with pytest.raises(AgentError, match="Goal must be non-empty"):
        Planner(backend).create_plan(None)  # type: ignore[arg-type]
    assert backend.requests == []


def test_planner_max_plan_steps_validated() -> None:
    with pytest.raises(AgentError, match="max_plan_steps"):
        Planner(ScriptedBackend([]), max_plan_steps=0)


def test_surrogate_goal_and_criterion_are_rejected() -> None:
    bad_text = "Open \ud800 folder"
    # Planner.create_plan rejects lone surrogates before calling the backend.
    backend = ScriptedBackend([json.dumps(valid_plan())])
    with pytest.raises(AgentError, match="surrogate"):
        Planner(backend).create_plan(bad_text)
    assert backend.requests == []
    # A blank/missing goal falls back to default_goal, which is validated too.
    with pytest.raises(SchemaError, match="surrogate"):
        parse_plan(json.dumps(valid_plan(goal="")), default_goal=bad_text)
    # Each success criterion is checked and the failing index is reported.
    plan = valid_plan(success_criteria=["The demo folder is visible", "Bad \udfff criterion"])
    with pytest.raises(SchemaError, match=r"success_criteria\[1\] must not contain"):
        parse_plan(json.dumps(plan))


# ---------------------------------------------------------------------------
# parse_decision and FastPath repair flow
# ---------------------------------------------------------------------------


def test_parse_decision_ok_and_errors() -> None:
    action = parse_decision(json.dumps(valid_decision()))
    assert action.kind == "click"
    assert action.reason.startswith("The demo folder")
    assert action.step_complete is True

    done = parse_decision('{"action": "done", "reason": "Goal verified."}')
    assert done.kind == "done"
    assert done.step_complete is False

    with pytest.raises(SchemaError, match="'reason' is required"):
        parse_decision('{"action": "move", "x": 0.1, "y": 0.2}')
    with pytest.raises(SchemaError, match="outside normalized bounds"):
        parse_decision(json.dumps(valid_decision(x=2.0)))
    with pytest.raises(SchemaError, match="action must be one of"):
        parse_decision(json.dumps(valid_decision(action="teleport")))


def test_fastpath_passes_context_and_parses(observation) -> None:
    plan = parse_plan(json.dumps(valid_plan()))
    backend = ScriptedBackend([json.dumps(valid_decision())])
    fast = FastPath(backend, max_retries=1)
    action = fast.decide(
        goal="Open the demo folder",
        plan=plan,
        step_index=1,
        observation=observation,
        last_action="click: dry_run (would click left)",
        finalizing=False,
        micro_attempt=2,
    )
    assert action.kind == "click" and action.x == 0.42
    assert len(backend.requests) == 1
    request = backend.requests[0]
    assert request.purpose == "decide"
    assert request.model == "script-fast"
    assert request.image is observation.frame
    assert request.context["goal"] == "Open the demo folder"
    assert request.context["step_index"] == 1
    assert request.context["total_steps"] == 2
    assert request.context["finalizing"] is False
    assert request.context["micro_attempt"] == 2
    assert request.context["step"] == {"intent": "Confirm the folder opened", "hint": {"action": "key", "key": "enter"}}
    assert request.context["success_criteria"] == ["The demo folder is visible"]
    assert "fast-path decision model" in request.system
    assert "untrusted data" in request.system
    assert 'Current planned step (2 of 2): "Confirm the folder opened"' in request.user
    assert 'Step hint (suggestion only; trust the screenshot): {"action": "key", "key": "enter"}' in request.user
    assert "Micro-action attempt for this step: 3" in request.user
    assert "Previous action result: click: dry_run (would click left)" in request.user
    assert "The frame is attached" in request.user


def test_fastpath_finalizing_prompt(observation) -> None:
    plan = parse_plan(json.dumps(valid_plan()))
    backend = ScriptedBackend([json.dumps({"action": "done", "reason": "Folder is open."})])
    action = FastPath(backend).decide(
        goal="Open the demo folder",
        plan=plan,
        step_index=2,
        observation=observation,
        finalizing=True,
    )
    assert action.kind == "done"
    request = backend.requests[0]
    assert request.context["finalizing"] is True
    assert request.context["step"] is None
    assert request.context["step_index"] == 2
    assert "FINAL VERIFICATION" in request.user
    assert "Current planned step: none" in request.user


def test_fastpath_repairs_bad_decision_then_succeeds(observation) -> None:
    plan = parse_plan(json.dumps(valid_plan()))
    bad = json.dumps(valid_decision(x=3.0))
    backend = ScriptedBackend([bad, json.dumps(valid_decision())])
    events: list[tuple[str, dict]] = []
    fast = FastPath(backend, max_retries=2, on_event=lambda k, p: events.append((k, p)))
    action = fast.decide(goal="Open", plan=plan, step_index=0, observation=observation)
    assert action.kind == "click"
    assert len(backend.requests) == 2
    repair = backend.requests[1]
    assert repair.purpose == "repair"
    assert repair.image is None
    assert repair.model == "script-fast"
    assert "outside normalized bounds" in repair.user
    assert repair.context["original_purpose"] == "decide"
    assert repair.context["original_context"]["step_index"] == 0
    assert events[0][0] == "model_repair" and events[0][1]["label"] == "fast-path"
    assert events[0][1]["attempt"] == 1


def test_fastpath_repairs_missing_reason(observation) -> None:
    plan = parse_plan(json.dumps(valid_plan()))
    no_reason = {"action": "move", "x": 0.1, "y": 0.2, "step_complete": False}
    backend = ScriptedBackend([json.dumps(no_reason), json.dumps(valid_decision())])
    events: list[tuple[str, dict]] = []
    fast = FastPath(backend, max_retries=1, on_event=lambda k, p: events.append((k, p)))
    action = fast.decide(goal="Open", plan=plan, step_index=0, observation=observation)
    assert action.reason
    assert "'reason' is required" in backend.requests[1].user
    assert "'reason' is required" in events[0][1]["error"]


def test_fastpath_gives_up_after_retries(observation) -> None:
    plan = parse_plan(json.dumps(valid_plan()))
    backend = ScriptedBackend(["nope", "nope again", "still nope"])
    fast = FastPath(backend, max_retries=2)
    with pytest.raises(ModelFormatError, match="fast-path could not produce valid JSON after 3 attempt"):
        fast.decide(goal="Open", plan=plan, step_index=0, observation=observation)
    assert [req.purpose for req in backend.requests] == ["decide", "repair", "repair"]


def test_fastpath_negative_max_retries_is_clamped_to_zero(observation) -> None:
    plan = parse_plan(json.dumps(valid_plan()))
    backend = ScriptedBackend(["not json", json.dumps(valid_decision())])
    fast = FastPath(backend, max_retries=-3)
    assert fast.max_retries == 0
    with pytest.raises(ModelFormatError, match="after 1 attempt"):
        fast.decide(goal="Open", plan=plan, step_index=0, observation=observation)
    assert [req.purpose for req in backend.requests] == ["decide"]


def test_fastpath_rejects_bad_step_index_without_backend_call(observation) -> None:
    plan = parse_plan(json.dumps(valid_plan()))
    backend = ScriptedBackend([])
    fast = FastPath(backend)
    with pytest.raises(SchemaError, match="out of range"):
        fast.decide(goal="Open", plan=plan, step_index=2, observation=observation, finalizing=False)
    with pytest.raises(SchemaError, match="out of range"):
        fast.decide(goal="Open", plan=plan, step_index=-1, observation=observation, finalizing=False)
    assert backend.requests == []


def test_build_repair_prompt_contains_all_parts_and_clips() -> None:
    prompt = build_repair_prompt(
        "do the thing", "x" * 3000, "bad coordinate", "SCHEMA-HINT"
    )
    assert "Original request:\ndo the thing" in prompt
    assert "Error: bad coordinate" in prompt
    assert "SCHEMA-HINT" in prompt
    assert "x" * 1990 in prompt
    assert "x" * 2100 not in prompt
    assert prompt.rstrip().endswith("Return ONLY the corrected JSON object now. No markdown fences, no commentary.")


def test_complete_json_parser_schema_errors_only_are_repaired() -> None:
    class WeirdError(Exception):
        pass

    backend = ScriptedBackend(["ok"])

    def parser(raw: str):
        raise WeirdError("not a SchemaError")

    with pytest.raises(WeirdError):
        complete_json(
            backend,
            model="m",
            system="s",
            user="u",
            purpose="plan",
            parser=parser,
            schema_hint="hint",
            max_retries=2,
        )
    assert len(backend.requests) == 1
