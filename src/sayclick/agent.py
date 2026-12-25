"""The sayclick agent loop.

For each tick:
    capture screen -> downscale -> perception adapter -> fast-path decision
    -> bounds validation -> execute (or dry-run simulate) -> JSONL trace

The planner model is called once up front (and only through structured JSON
with repair retries) to turn the goal into milestones. The cheap fast-path
model chooses every micro-action and makes the final "done" call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from .backends.base import Backend
from .config import Config
from .errors import AgentError, SayClickError, ScreenUnavailableError
from .executor import ActionExecutor
from .fastpath import FastPath
from .perception import Observation, PerceptionAdapter
from .planner import Plan, Planner
from .safety import KillSwitch
from .screen import ScreenFrame, capture_screen, make_synthetic_frame
from .trace import TRACE_VERSION, TraceWriter, default_trace_path
from .util import contains_surrogate

EventCallback = Callable[[dict[str, Any]], None]

RUN_STATUSES = ("completed", "budget_exhausted", "stalled", "killed", "error")


@dataclass
class RunResult:
    status: str
    goal: str
    backend: str
    dry_run: bool
    plan: Optional[Plan]
    actions_executed: int
    steps_completed: int
    trace_path: Path
    elapsed_ms: float
    max_steps: int = 0
    message: str = ""
    trace_events: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def completed(self) -> bool:
        return self.status == "completed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "goal": self.goal,
            "backend": self.backend,
            "dry_run": self.dry_run,
            "plan": self.plan.to_dict() if self.plan is not None else None,
            "actions_executed": self.actions_executed,
            "steps_completed": self.steps_completed,
            "max_steps": self.max_steps,
            "trace_path": str(self.trace_path),
            "elapsed_ms": round(self.elapsed_ms, 3),
            "message": self.message,
        }


class Agent:
    """Executes a natural-language goal against a pluggable model backend."""

    def __init__(
        self,
        config: Config,
        backend: Backend,
        *,
        executor: Optional[ActionExecutor] = None,
        capture_fn: Optional[Callable[[], ScreenFrame]] = None,
        on_event: Optional[EventCallback] = None,
        planner: Optional[Planner] = None,
        fastpath: Optional[FastPath] = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.backend = backend
        self.on_event = on_event
        self._clock = clock
        self._sleep = sleep
        self._capture_fn = capture_fn
        self._trace: Optional[TraceWriter] = None

        self.mock = getattr(backend, "name", "") == "mock"
        # The mock backend is ALWAYS dry-run: it must never touch real input,
        # even if the caller forgot dry_run or asked for live mode.
        self.dry_run = bool(config.dry_run) or self.mock
        self.max_steps = int(config.max_steps)
        self.perception = PerceptionAdapter()

        self.planner = planner or Planner(
            backend,
            max_plan_steps=config.max_plan_steps,
            max_retries=config.max_retries,
            on_event=self._model_event_sink,
        )
        self.fastpath = fastpath or FastPath(
            backend,
            max_retries=config.max_retries,
            on_event=self._model_event_sink,
        )

        self._owns_kill_switch = False
        self._kill_switch: Optional[Any] = None
        if executor is None:
            if self.dry_run:
                self.executor = ActionExecutor(
                    dry_run=True, kill_switch=None, settle_ms=config.settle_ms
                )
            else:
                self._kill_switch = KillSwitch(config.kill_switch, enabled=True)
                self._owns_kill_switch = True
                self.executor = ActionExecutor(
                    dry_run=False,
                    kill_switch=self._kill_switch,
                    settle_ms=config.settle_ms,
                )
        elif self.dry_run:
            # Never let an injected live executor bypass dry-run or mock mode.
            # Only a real ActionExecutor is trusted after forcing dry_run=True;
            # unknown custom executors are replaced with a safe dry-run executor.
            forced = False
            if isinstance(executor, ActionExecutor):
                try:
                    executor.dry_run = True
                    forced = executor.dry_run is True
                except Exception:
                    forced = False
            self.executor = (
                executor
                if forced
                else ActionExecutor(dry_run=True, kill_switch=None, settle_ms=config.settle_ms)
            )
            self._kill_switch = None
        else:
            self.executor = executor
            self._kill_switch = getattr(executor, "kill_switch", None)

    # ------------------------------------------------------------------
    # Events and perception helpers
    # ------------------------------------------------------------------

    def _model_event_sink(self, event_type: str, payload: dict[str, Any]) -> None:
        if self._trace is not None:
            self._record(self._trace, event_type, **payload)

    def _record(self, writer: TraceWriter, event_type: str, **fields: Any) -> dict[str, Any]:
        event = writer.write({"type": event_type, **fields})
        if self.on_event is not None:
            self.on_event(event)
        return event

    def _capture(self) -> ScreenFrame:
        if self._capture_fn is not None:
            return self._capture_fn()
        if self.mock:
            return make_synthetic_frame()
        return capture_screen(
            max_width=self.config.max_width, jpeg_quality=self.config.jpeg_quality
        )

    def _observe(self, trace: TraceWriter, *, stage: str) -> Observation:
        try:
            frame = self._capture()
        except ScreenUnavailableError as exc:
            if not self.dry_run:
                raise
            self._record(
                trace,
                "warning",
                code="screen_unavailable_fallback",
                stage=stage,
                message=(
                    f"Screen capture unavailable ({exc}); using a synthetic dry-run frame instead."
                ),
            )
            frame = make_synthetic_frame()
        return self.perception.adapt(frame)

    def _kill_requested(self) -> bool:
        if self._kill_switch is None:
            return False
        return bool(self._kill_switch.poll())

    @staticmethod
    def _frame_info(observation: Observation) -> dict[str, Any]:
        """Coordinate space for actions: original display pixels when known.

        The model sees a downscaled frame, but normalized coordinates map to
        the full-resolution screen so live clicks land on the right physical
        pixel regardless of ``max_width``.
        """

        frame = observation.frame
        width = frame.input_width
        height = frame.input_height
        info: dict[str, Any] = {"width": width, "height": height, "source": frame.source}
        if (width, height) != (frame.width, frame.height):
            info["capture_width"] = frame.width
            info["capture_height"] = frame.height
        return info

    def _safe_finish(
        self,
        trace: TraceWriter,
        *,
        status: str,
        actions_executed: int,
        steps_completed: int,
        elapsed_ms: float,
        message: str = "",
        trace_path: Path,
    ) -> None:
        fields: dict[str, Any] = {
            "status": status,
            "actions_executed": actions_executed,
            "steps_completed": steps_completed,
            "elapsed_ms": round(elapsed_ms, 3),
            "trace": str(trace_path),
        }
        if message:
            fields["message"] = message
        try:
            self._record(trace, "finish", **fields)
        except Exception:
            # Never mask the original failure if the trace itself cannot be written.
            pass

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self, goal: str, *, trace_path: Optional[str | Path] = None) -> RunResult:
        cleaned_goal = goal.strip() if isinstance(goal, str) else ""
        if not cleaned_goal:
            raise AgentError("Goal must be non-empty text.")
        if contains_surrogate(cleaned_goal):
            raise AgentError("Goal must not contain invalid Unicode surrogate code points.")

        path = Path(trace_path) if trace_path is not None else default_trace_path(self.config.trace_dir)
        trace = TraceWriter(path)
        self._trace = trace
        start_time = self._clock()
        actions_executed = 0
        steps_completed = 0
        plan: Optional[Plan] = None
        status = "error"
        message = ""
        kill_started = False

        mode = "mock" if self.mock else ("dry_run" if self.dry_run else "live")
        try:
            if self._owns_kill_switch and isinstance(self._kill_switch, KillSwitch):
                self._kill_switch.start()
                kill_started = True

            self._record(
                trace,
                "run_start",
                version=TRACE_VERSION,
                goal=cleaned_goal,
                backend=self.backend.name,
                dry_run=self.dry_run,
                mode=mode,
                planner_model=self.backend.planner_model,
                fast_model=self.backend.fast_model,
                max_steps=self.max_steps,
                config_path=self.config.config_path,
            )

            initial = self._observe(trace, stage="initial")
            self._record(
                trace,
                "frame",
                stage="initial",
                width=initial.frame.width,
                height=initial.frame.height,
                source=initial.frame.source,
                media_type=initial.frame.media_type,
                bytes=len(initial.frame.image_bytes),
                original_width=initial.frame.original_width,
                original_height=initial.frame.original_height,
            )

            plan = self.planner.create_plan(cleaned_goal, initial)
            self._record(
                trace,
                "plan",
                goal=plan.goal,
                summary=plan.summary,
                success_criteria=list(plan.success_criteria),
                steps=[step.to_dict() for step in plan.steps],
            )

            decision_goal = plan.goal or cleaned_goal
            step_index = 0
            micro_count = 0
            last_action = "none (this is the first decision)"
            max_micro = int(self.config.micro_steps_per_plan_step)
            total_steps = len(plan.steps)

            while True:
                if self._kill_requested():
                    status = "killed"
                    message = "kill switch triggered before the next decision"
                    break

                finalizing = step_index >= total_steps
                if not finalizing and micro_count >= max_micro:
                    status = "stalled"
                    message = (
                        f"fast-path did not complete planned step {step_index + 1} "
                        f"within {max_micro} micro-action(s)"
                    )
                    break

                tick_start = self._clock()
                observation = self._observe(
                    trace, stage="final_check" if finalizing else f"step_{step_index + 1}"
                )
                frame_info = self._frame_info(observation)
                decision = self.fastpath.decide(
                    goal=decision_goal,
                    plan=plan,
                    step_index=step_index,
                    observation=observation,
                    last_action=last_action,
                    finalizing=finalizing,
                    micro_attempt=micro_count,
                )
                self._record(
                    trace,
                    "decision",
                    phase="final_check" if finalizing else "step",
                    step_index=None if finalizing else step_index,
                    total_steps=total_steps,
                    step_intent=None if finalizing else plan.steps[step_index].intent,
                    micro_attempt=None if finalizing else micro_count + 1,
                    frame=frame_info,
                    action=decision.to_dict(),
                )

                if decision.kind == "done":
                    status = "completed"
                    break

                if actions_executed >= self.max_steps:
                    status = "budget_exhausted"
                    message = (
                        f"max-step budget of {self.max_steps} action(s) reached before completion"
                    )
                    break

                result = self.executor.execute(decision, frame_info["width"], frame_info["height"])
                actions_executed += 1
                self._record(
                    trace,
                    "action",
                    step_index=None if finalizing else step_index,
                    finalizing=finalizing,
                    action=decision.to_dict(),
                    status=result.status,
                    pixels=list(result.pixels) if result.pixels is not None else None,
                    frame=frame_info,
                    detail=result.detail,
                    driver=result.driver,
                    duration_ms=round(result.duration_ms, 3),
                )

                if result.status == "killed":
                    status = "killed"
                    message = "kill switch triggered during action execution"
                    break

                last_action = f"{decision.kind}: {result.status} ({result.detail})"
                if not finalizing:
                    micro_count += 1
                    if decision.step_complete:
                        step_index += 1
                        steps_completed += 1
                        micro_count = 0

                # Live mode respects the configured capture/decision rate; dry-run
                # and mock execute as fast as possible so demos and tests stay snappy.
                if not self.dry_run:
                    min_interval = 1.0 / max(0.1, float(self.config.fps))
                    remaining = min_interval - (self._clock() - tick_start)
                    if remaining > 0:
                        self._sleep(remaining)

            elapsed_ms = (self._clock() - start_time) * 1000.0
            finish_fields: dict[str, Any] = {
                "status": status,
                "actions_executed": actions_executed,
                "steps_completed": steps_completed,
                "elapsed_ms": round(elapsed_ms, 3),
                "trace": str(path),
            }
            if message:
                finish_fields["message"] = message
            self._record(trace, "finish", **finish_fields)
            return RunResult(
                status=status,
                goal=cleaned_goal,
                backend=self.backend.name,
                dry_run=self.dry_run,
                plan=plan,
                actions_executed=actions_executed,
                steps_completed=steps_completed,
                trace_path=path,
                elapsed_ms=elapsed_ms,
                max_steps=self.max_steps,
                message=message,
            )

        except KeyboardInterrupt:
            elapsed_ms = (self._clock() - start_time) * 1000.0
            message = "interrupted by keyboard"
            self._safe_finish(
                trace,
                status="killed",
                actions_executed=actions_executed,
                steps_completed=steps_completed,
                elapsed_ms=elapsed_ms,
                message=message,
                trace_path=path,
            )
            raise

        except BaseException as exc:
            elapsed_ms = (self._clock() - start_time) * 1000.0
            message = str(exc) if isinstance(exc, SayClickError) else f"{type(exc).__name__}: {exc}"
            try:
                self._record(
                    trace,
                    "error",
                    code=type(exc).__name__,
                    message=message,
                )
            except Exception:
                pass
            self._safe_finish(
                trace,
                status="error",
                actions_executed=actions_executed,
                steps_completed=steps_completed,
                elapsed_ms=elapsed_ms,
                message=message,
                trace_path=path,
            )
            raise

        finally:
            if kill_started and isinstance(self._kill_switch, KillSwitch):
                self._kill_switch.stop()
            trace.close()
            self._trace = None
