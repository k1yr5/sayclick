"""Command-line interface for sayclick."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from typing import Any, Mapping, Optional, Sequence

from ._version import __version__
from .agent import Agent
from .backends import Backend, create_backend
from .config import Config, SUPPORTED_BACKENDS, load_config
from .doctor import run_doctor
from .errors import ConfigError, SayClickError
from .planner import Planner
from .trace import replay_trace
from .voice import listen

EPILOG = """examples:
  sayclick doctor
  sayclick run "Open the demo folder and verify the results" --mock
  sayclick run "Open the demo folder and verify the results" --dry-run
  sayclick plan "Summarize the open browser tab" --backend ollama
  sayclick replay traces/run-20261225-120000-ab12cd.jsonl
  sayclick voice --seconds 5
"""

EXIT_OK = 0
EXIT_INCOMPLETE = 1
EXIT_ERROR = 2
EXIT_KILLED = 3
EXIT_INTERRUPTED = 130


def _configure_stdio() -> None:
    """Make CLI output safe on Windows redirected stdout/stderr (e.g. cp1254).

    Interactive Windows consoles are already UTF-8; pipes and files use the
    ANSI code page, where emoji and RTL text raise UnicodeEncodeError. Writing
    UTF-8 fixes that, and backslashreplace keeps lone surrogates printable.
    """

    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, OSError, ValueError):
            continue


def _render_json(payload: Any, *, what: str) -> str:
    """Serialize strict JSON; never emit bare NaN/Infinity."""

    try:
        return json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise SayClickError(f"Could not render {what} as strict JSON: {exc}") from exc


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def _add_config_option(parser: argparse.ArgumentParser, *, hidden_default: bool) -> None:
    parser.add_argument(
        "--config",
        metavar="PATH",
        default=argparse.SUPPRESS if hidden_default else None,
        help="Path to sayclick.toml (default: $SAYCLICK_CONFIG, then ./sayclick.toml)",
    )


def _add_run_flags(parser: argparse.ArgumentParser) -> None:
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and print intended actions without executing them",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Actually control mouse/keyboard (dry-run is the config default; mock is always dry-run)",
    )
    parser.add_argument("--mock", action="store_true", help="Force the offline mock backend (3-step simulation)")
    parser.add_argument(
        "--backend",
        choices=SUPPORTED_BACKENDS,
        default=None,
        help="Model backend (overrides config: openai, anthropic, ollama, mock)",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=None,
        metavar="N",
        help="Override the maximum number of executed actions (budget)",
    )
    parser.add_argument("--trace", metavar="PATH", default=None, help="Write the JSONL trace to this path")
    _add_config_option(parser, hidden_default=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sayclick",
        description="Say it. It clicks. A voice + screen computer-use agent that works with any model.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"sayclick {__version__}")
    _add_config_option(parser, hidden_default=False)
    sub = parser.add_subparsers(dest="command", required=True, metavar="{doctor,run,plan,replay,voice}")

    doctor = sub.add_parser(
        "doctor",
        help="Check Python, config, model config, screen, audio, input driver, and voice extras",
        description="Run environment and configuration checks.",
    )
    _add_config_option(doctor, hidden_default=True)

    run = sub.add_parser(
        "run",
        help="Run a goal against the screen (dry-run by default; --mock for an offline 3-step demo)",
        description="Capture the screen, plan with the planner model, and act via the fast-path model.",
    )
    run.add_argument("goal", help="Natural-language goal, e.g. \"Open the demo folder\"")
    _add_run_flags(run)

    plan = sub.add_parser(
        "plan",
        help="Create a text-only plan (action list) without capturing the screen or executing anything",
        description="Ask the planner model for a JSON plan without screen capture or execution.",
    )
    plan.add_argument("goal", help="Natural-language goal to plan")
    plan.add_argument("--mock", action="store_true", help="Use the offline mock backend")
    plan.add_argument("--backend", choices=SUPPORTED_BACKENDS, default=None, help="Model backend")
    plan.add_argument("--json", action="store_true", help="Print the plan as JSON")
    _add_config_option(plan, hidden_default=True)

    replay = sub.add_parser(
        "replay",
        help="Deterministically re-enact a trace as a validated dry-run (nothing is executed)",
        description="Load a JSONL trace, re-validate every recorded action against its frame bounds, "
        "and print the intended actions.",
    )
    replay.add_argument("trace", metavar="TRACE", help="Path to a trace JSONL file")
    replay.add_argument("--json", action="store_true", help="Print replay details as JSON")

    voice = sub.add_parser(
        "voice",
        help="Speak a goal (optional voice extras), transcribe it locally, then run it",
        description="Record a short clip with sounddevice, transcribe locally with faster-whisper, "
        "and run the transcript as the goal. Requires: pip install \"sayclick[voice]\".",
    )
    voice.add_argument("--seconds", type=float, default=5.0, metavar="N", help="Recording length in seconds (0.5-60)")
    voice.add_argument(
        "--whisper-model",
        default="base",
        metavar="NAME",
        help="faster-whisper model name or path (default: base)",
    )
    _add_run_flags(voice)
    return parser


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _num(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "?"
    text = f"{float(value):.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _action_brief(action: Mapping[str, Any]) -> str:
    kind = action.get("action", "?")
    if kind == "move":
        return f"move ({_num(action.get('x'))}, {_num(action.get('y'))})"
    if kind == "click":
        clicks = action.get("clicks", 1)
        times = f" x{clicks}" if isinstance(clicks, int) and clicks > 1 else ""
        return f"click {action.get('button', 'left')}{times} ({_num(action.get('x'))}, {_num(action.get('y'))})"
    if kind == "scroll":
        return (
            f"scroll {action.get('direction', '?')} {action.get('amount', '?')} "
            f"({_num(action.get('x'))}, {_num(action.get('y'))})"
        )
    if kind == "wait":
        return f"wait {_num(action.get('seconds'))}s"
    if kind == "type":
        text = json.dumps(str(action.get("text", "")), ensure_ascii=True)
        if len(text) > 42:
            text = text[:39] + '..."'
        return f"type {text}"
    if kind == "key":
        return f"press {action.get('key', '?')}"
    if kind == "done":
        return "done"
    return str(kind)


def _yes_no(value: Any) -> str:
    return "yes" if value else "no"


def format_event_lines(event: Mapping[str, Any]) -> list[str]:
    """Pure event -> transcript line formatter (shared by CLI and tests)."""

    kind = event.get("type")
    if kind == "run_start":
        return [
            f"[start] backend={event.get('backend')} | mode={event.get('mode')} | "
            f"dry-run={_yes_no(event.get('dry_run'))} | planner={event.get('planner_model')} | "
            f"fast={event.get('fast_model')}"
        ]
    if kind == "frame":
        if event.get("stage") != "initial":
            return []
        try:
            kb = float(event.get("bytes", 0)) / 1024.0
        except (TypeError, ValueError):
            kb = 0.0
        return [
            f"[frame] {event.get('width')}x{event.get('height')} via {event.get('source')} "
            f"({kb:.1f} KB, {event.get('media_type', 'image')})"
        ]
    if kind == "plan":
        steps = event.get("steps")
        steps = steps if isinstance(steps, list) else []
        lines = [f"[plan] {len(steps)} step(s) - {event.get('summary', '')}"]
        for index, step in enumerate(steps):
            if not isinstance(step, Mapping):
                continue
            hint = step.get("hint")
            hint_text = f"  [hint: {_action_brief(hint)}]" if isinstance(hint, Mapping) else ""
            lines.append(f"  {index + 1}. {step.get('intent', '')}{hint_text}")
        return lines
    if kind == "decision":
        action = event.get("action")
        action = action if isinstance(action, Mapping) else {}
        brief = _action_brief(action)
        reason = action.get("reason", "")
        suffix = f" - {reason}" if reason else ""
        if event.get("phase") == "final_check":
            return [f"[final check] fast-path -> {brief}{suffix}"]
        step_number = event.get("step_index", 0)
        step_number = step_number + 1 if isinstance(step_number, int) else "?"
        total = event.get("total_steps", "?")
        return [f"[step {step_number}/{total}] decide: {brief}{suffix}"]
    if kind == "action":
        status = event.get("status")
        detail = event.get("detail", "")
        if status == "dry_run":
            return [f"[DRY-RUN] {detail}"]
        if status == "executed":
            try:
                ms = float(event.get("duration_ms", 0.0))
            except (TypeError, ValueError):
                ms = 0.0
            return [f"[action] {detail} (driver={event.get('driver', '?')}, {ms:.0f} ms)"]
        if status == "killed":
            return [f"[killed] {detail}"]
        return [f"[action:{status}] {detail}"]
    if kind == "model_repair":
        return [
            f"[repair {event.get('attempt', '?')}/{event.get('max_attempts', '?')}] "
            f"{event.get('label', 'model')}: {event.get('error', '')} - retrying with a repair prompt"
        ]
    if kind == "warning":
        return [f"[warn] {event.get('message', '')}"]
    if kind == "error":
        return [f"[error] {event.get('message', '')}"]
    if kind == "finish":
        try:
            seconds = float(event.get("elapsed_ms", 0.0)) / 1000.0
        except (TypeError, ValueError):
            seconds = 0.0
        line = (
            f"[finish] {event.get('status')} - {event.get('actions_executed', 0)} action(s), "
            f"{event.get('steps_completed', 0)} step(s), {seconds:.2f}s | trace: {event.get('trace', '')}"
        )
        if event.get("message"):
            line += f" | {event.get('message')}"
        return [line]
    return []


def _print_event(event: Mapping[str, Any]) -> None:
    for line in format_event_lines(event):
        print(line, flush=True)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _resolve_config_for_action(
    config: Config, args: argparse.Namespace, env: Mapping[str, str]
) -> Config:
    backend_choice = getattr(args, "backend", None)
    if getattr(args, "mock", False):
        if backend_choice and backend_choice != "mock":
            raise ConfigError("use either --mock or --backend; --mock forces the mock backend")
        backend_choice = "mock"
    if backend_choice:
        config = config.with_backend(backend_choice, env=env)
    if getattr(args, "dry_run", False):
        config = replace(config, dry_run=True)
    elif getattr(args, "live", False):
        config = replace(config, dry_run=False)
    max_steps = getattr(args, "max_steps", None)
    if max_steps is not None:
        if not 1 <= max_steps <= 200:
            raise ConfigError("--max-steps must be between 1 and 200")
        config = replace(config, max_steps=max_steps)
    return config


def _cmd_doctor(args: argparse.Namespace, config: Config) -> int:
    checks = run_doctor(config)
    width = max(len(check.name) for check in checks)
    print(f"sayclick doctor (v{__version__})", flush=True)
    for check in checks:
        print(f"{check.status.upper():<4}  {check.name:<{width}}  {check.detail}", flush=True)
    failures = sum(1 for check in checks if check.status == "fail")
    warnings = sum(1 for check in checks if check.status == "warn")
    passed = len(checks) - failures - warnings
    print("", flush=True)
    if failures:
        print(f"{failures} failure(s), {passed} passed, {warnings} warning(s).", flush=True)
        return EXIT_INCOMPLETE
    print(f"OK - {passed} passed, {warnings} warning(s), 0 failures.", flush=True)
    return EXIT_OK


def _cmd_plan(args: argparse.Namespace, config: Config) -> int:
    backend = create_backend(config)
    planner = Planner(
        backend,
        max_plan_steps=config.max_plan_steps,
        max_retries=config.max_retries,
    )
    plan = planner.create_plan(args.goal)
    if args.json:
        print(_render_json(plan.to_dict(), what="plan"), flush=True)
        return EXIT_OK
    print(
        f"Plan ({backend.name}, planner={backend.planner_model}, {len(plan.steps)} step(s), text-only)",
        flush=True,
    )
    print(f"Goal: {plan.goal}", flush=True)
    print(f"Summary: {plan.summary}", flush=True)
    if plan.success_criteria:
        print("Success criteria:", flush=True)
        for item in plan.success_criteria:
            print(f"  - {item}", flush=True)
    print("Steps:", flush=True)
    for step in plan.steps:
        hint = f"  [hint: {_action_brief(step.hint.spec_dict())}]" if step.hint is not None else ""
        print(f"  {step.index + 1}. {step.intent}{hint}", flush=True)
    return EXIT_OK


def _cmd_replay(args: argparse.Namespace) -> int:
    result = replay_trace(args.trace)
    if args.json:
        print(_render_json(result.to_dict(), what="replay output"), flush=True)
        return EXIT_OK
    trace = result.trace
    print(f"Replay (dry-run) - {trace.path}", flush=True)
    print(f"Goal: {trace.goal or '(not recorded)'}", flush=True)
    print(
        f"Run: backend={trace.backend or '?'} | recorded dry_run={_yes_no(trace.dry_run)} | "
        f"recorded status={trace.status}",
        flush=True,
    )
    plan = trace.plan
    if isinstance(plan, Mapping):
        steps = plan.get("steps")
        count = len(steps) if isinstance(steps, list) else 0
        print(f"Plan: {count} step(s) - {plan.get('summary', '')}", flush=True)
    for step in result.steps:
        recorded = step.recorded
        if step.would is not None:
            print(
                f"[{step.step_label}] DRY-RUN: {step.would}  "
                f"(recorded status={recorded.status}, frame={recorded.frame_width}x{recorded.frame_height})",
                flush=True,
            )
        else:
            print(
                f"[{step.step_label}] SKIP: {recorded.action.kind} ({step.skipped_reason})",
                flush=True,
            )
    finish = trace.finish
    if isinstance(finish, Mapping):
        print(
            f"Recorded finish: {finish.get('status', '?')} | "
            f"actions={finish.get('actions_executed', '?')}",
            flush=True,
        )
    else:
        print("Recorded finish: none (trace may be incomplete)", flush=True)
    print(
        f"Replay OK - {result.replayed_count} action(s) validated as dry-run, "
        f"{result.skipped_count} skipped. Nothing was executed.",
        flush=True,
    )
    return EXIT_OK


def _execute_run(
    config: Config,
    args: argparse.Namespace,
    goal: str,
    *,
    backend: Optional[Backend] = None,
) -> int:
    backend = backend or create_backend(config)
    if getattr(args, "live", False) and backend.name == "mock":
        print(
            "sayclick: note: the mock backend always runs in dry-run simulation; --live is ignored.",
            file=sys.stderr,
            flush=True,
        )
    agent = Agent(config, backend, on_event=_print_event)
    result = agent.run(goal, trace_path=getattr(args, "trace", None))
    if result.status == "completed":
        return EXIT_OK
    if result.status == "killed":
        print(
            f"sayclick: stopped by kill switch ({result.message}); trace: {result.trace_path}",
            file=sys.stderr,
            flush=True,
        )
        return EXIT_KILLED
    if result.status == "budget_exhausted":
        print(
            f"sayclick: goal not completed ({result.message}); trace: {result.trace_path}",
            file=sys.stderr,
            flush=True,
        )
        return EXIT_INCOMPLETE
    if result.status == "stalled":
        print(f"sayclick: {result.message}; trace: {result.trace_path}", file=sys.stderr, flush=True)
        return EXIT_INCOMPLETE
    print(
        f"sayclick: run ended with status {result.status}; trace: {result.trace_path}",
        file=sys.stderr,
        flush=True,
    )
    return EXIT_INCOMPLETE


def _cmd_voice(args: argparse.Namespace, config: Config) -> int:
    backend = create_backend(config)
    heard = listen(seconds=args.seconds, whisper_model=args.whisper_model)
    print(f'[voice] Heard: "{heard}"', flush=True)
    return _execute_run(config, args, heard, backend=backend)


def main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    env = os.environ
    try:
        if args.command == "replay":
            return _cmd_replay(args)

        config = load_config(getattr(args, "config", None), env=env)

        if args.command == "doctor":
            return _cmd_doctor(args, config)

        resolved = _resolve_config_for_action(config, args, env)

        if args.command == "run":
            return _execute_run(resolved, args, args.goal)
        if args.command == "plan":
            return _cmd_plan(args, resolved)
        if args.command == "voice":
            return _cmd_voice(args, resolved)
        parser.error(f"unknown command {args.command!r}")
        return EXIT_ERROR  # pragma: no cover
    except KeyboardInterrupt:
        print("\nsayclick: interrupted", file=sys.stderr, flush=True)
        return EXIT_INTERRUPTED
    except SayClickError as exc:
        print(f"sayclick: error: {exc}", file=sys.stderr, flush=True)
        return int(getattr(exc, "exit_code", EXIT_ERROR))
