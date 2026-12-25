# sayclick architecture

This is the engineering tour of sayclick 0.1.0: how a spoken or typed goal
becomes a validated mouse click, where every safety check lives, what the trace
file contains, and how each part fails. It describes the code in `src/sayclick/`
as shipped, not a roadmap.

- [Design goals and non-goals](#design-goals-and-non-goals)
- [Module map](#module-map)
- [The loop at a glance](#the-loop-at-a-glance)
- [Perception loop](#perception-loop)
- [Planner and fast path](#planner-and-fast-path)
- [Action schema and validation](#action-schema-and-validation)
- [Action executor and kill switch](#action-executor-and-kill-switch)
- [Trace format and replay](#trace-format-and-replay)
- [Failure modes](#failure-modes)
- [Known limitations](#known-limitations)
- [Extension points](#extension-points)

## Design goals and non-goals

**Goals**

1. **Any model, thin adapters.** Every backend is plain HTTP from the standard
   library. No vendor SDKs, no required dependencies. A new provider is one
   class implementing `Backend.complete(request) -> str`.
2. **Review before action.** Dry-run is the default. Live control requires an
   explicit `--live` (or `dry_run = false`) and is impossible with the mock
   backend.
3. **Small, verifiable steps.** A planner breaks the goal into milestones; a
   fast model picks exactly one micro-action per fresh frame; every action is
   schema-validated and bounds-checked before it executes.
4. **Everything is traceable and replayable.** Each run writes JSONL that can be
   re-validated offline with `sayclick replay`.
5. **Bounded by construction.** Step budgets, per-step micro budgets, request
   timeouts, finite retries, and a kill switch. No unbounded loops.

**Non-goals for 0.1.0**

Native GUI apps, MCP servers, background operation inside another app, pointer
takeover detection, drag actions, multi-monitor capture, streaming/partial
voice input, and click-level confirmation dialogs. Some of these exist in
sibling projects; see [COMPARISON.md](COMPARISON.md) for an honest matrix.

## Module map

| Module | Responsibility |
| --- | --- |
| `cli.py` | `argparse` CLI: `doctor`, `run`, `plan`, `replay`, `voice`; formats trace events into terminal lines; maps run status to exit codes |
| `config.py` | Loads defaults, `sayclick.toml`, and `SAYCLICK_*` env vars; validates every value and range; resolves API keys |
| `agent.py` | The loop: capture, observe, plan, decide, execute, trace, finish |
| `planner.py` | Planner prompt call and `Plan` / `PlanStep` validation |
| `fastpath.py` | Fast-path decision call and `Action` parsing (reason required) |
| `prompts.py` | All prompt text: planner system/user, fast-path system/user, repair prompt, schema hints |
| `parsing.py` | Robust JSON extraction from model text and the shared repair-retry loop |
| `perception.py` | Turns a `ScreenFrame` into an `Observation` (base64, data URL, text summary) |
| `screen.py` | Screen capture backends, downscaling, PNG/JPEG encoding, synthetic frame |
| `actions.py` | Action schema, validation limits, normalized-to-pixel resolution, human descriptions |
| `executor.py` | Live input drivers and `ActionExecutor` (dry-run simulation or real input) |
| `safety.py`, `hotkeys.py` | `KillSwitch` latch, key names, Windows virtual-key codes, pynput key mapping |
| `trace.py` | JSONL `TraceWriter`, `load_trace`, `replay_trace` |
| `backends/` | `Backend` protocol, `ChatRequest`, OpenAI-compatible, Anthropic, Ollama, mock, stdlib `HttpClient` |
| `voice.py`, `audio.py` | Optional speech capture plus local `faster-whisper` transcription; microphone detection for `doctor` |
| `doctor.py` | Environment checks: Python, config, model config, screen, audio, input drivers, voice extras |
| `errors.py` | Exception hierarchy so expected failures print one line, not a traceback |

## The loop at a glance

```text
sayclick run "goal" [--live]
        │
        ▼
load_config() ──► create_backend()          missing key fails here, before any capture
        │
        ▼
TraceWriter(trace_path)                      traces/run-YYYYMMDD-HHMMSS-xxxxxx.jsonl
        │
        ├─► run_start event
        ├─► capture initial frame ─► Observation ─► frame event
        ├─► planner.create_plan(goal, observation) ─► plan event
        │
        ▼
   ┌──────────────────────────── tick ────────────────────────────┐
   │ kill switch fired?                         ─► status killed    │
   │ all plan steps attempted?                  ─► finalizing = true│
   │ micro_count >= micro_steps_per_plan_step?  ─► status stalled   │
   │ capture fresh frame ─► Observation                             │
   │ fast_path.decide(...) ─► decision event ─► Action              │
   │ action == done?                            ─► status completed │
   │ actions_executed >= max_steps?             ─► budget_exhausted │
   │ executor.execute(action, frame_w, frame_h) ─► action event     │
   │   result == killed?                        ─► status killed    │
   │ update last_action, micro_count, step_index                    │
   │ live mode only: sleep until 1/fps has elapsed since tick start │
   └────────────────────────────────────────────────────────────────┘
        │
        ▼
finish event ─► RunResult ─► exit code
```

Details that matter:

- **Mode** is recorded in `run_start` as `mock`, `dry_run`, or `live`.
  `Agent` computes `dry_run = config.dry_run or backend.name == "mock"`, so the
  mock backend can never execute live input even if `--live` is passed; the CLI
  prints a note and ignores the flag.
- **`done` is checked before the budget check.** A run that has spent its last
  allowed action can still finish cleanly if the next decision is `done`.
- **Budget accounting.** `max_steps` (default 12) counts executed actions, not
  ticks. `micro_steps_per_plan_step` (default 3) counts actions spent on the
  current milestone. When `step_complete` is true, the milestone advances and
  the micro counter resets.
- **Final verification.** Once every planned milestone has been attempted
  (`step_index >= len(plan.steps)`), the tick sets `finalizing = true`. In this
  phase there is no micro-step stall check: the fast model is asked to compare
  the latest frame with the goal and success criteria and either return `done`
  or one corrective action, until it finishes or hits the overall budget.
- **Rate limiting.** Live runs sleep the remainder of `1 / fps` after each tick
  (default at most 2 ticks per second). Dry-run and mock skip this so tests and
  demos stay fast. The executor separately sleeps `settle_ms` (250 ms) after
  each executed non-wait action so the UI can repaint before the next capture.
- **Failure writes.** `SayClickError` subclasses produce an `error` event and a
  `finish` event with status `error`, then propagate to the CLI, which prints a
  single `sayclick: error: ...` line and exits 2. `KeyboardInterrupt` writes
  `finish` with status `killed` and re-raises; the CLI exits 130.

## Perception loop

Perception is deliberately stateless and cheap. Every tick performs:

1. **Capture** (`screen.capture_screen(max_width, jpeg_quality)`). Candidate
   implementations are tried in order:
   - `pillow`: `PIL.ImageGrab.grab()` of the primary display, converted to RGB,
     resized to at most `max_width` (default 1280) with LANCZOS, encoded as JPEG
     at `jpeg_quality` (default 70).
   - `gdi` (Windows only): pure `ctypes` capture. `GetDC`, `CreateCompatibleDC`,
     `CreateCompatibleBitmap`, `BitBlt` with `CAPTUREBLT`, `GetDIBits`. The BGRA
     buffer is converted to RGB, nearest-neighbor downscaled, and encoded as PNG
     by a small stdlib encoder (`zlib` plus PNG chunks).
   - If every candidate fails, `ScreenUnavailableError` is raised with each
     failure listed.
2. **Fallback.** In dry-run (and mock), a capture failure does not abort the
   run. The agent records a `warning` event (`code: "screen_unavailable_fallback"`)
   and swaps in a deterministic synthetic 960 x 540 frame (`source: "synthetic"`).
   In live mode the error propagates and the run stops.
3. **Adapt** (`PerceptionAdapter.adapt`). The frame is base64-encoded once and
   wrapped in an `Observation` carrying the raw frame, `image_b64`, a data URL,
   and a short text summary such as `1280x720 JPEG (downscaled from 1920x1080,
   142.3 KB, source=pillow)` (or `1280x720 JPEG (142.3 KB, source=pillow)` when
   no downscale occurred). The summary goes into the prompt; the bytes go into
   the model request.
4. **Downscale, do not tile.** The model sees one downscaled primary-display
   frame per call. There is no OCR layer, no accessibility tree, no DOM, and no
   region cropping in 0.1.0. Coordinate accuracy comes from the model grounding
   targets in that one image, which is why frames are capped at 1280 pixels wide
   rather than sent at full Retina or 4K resolution.

Because coordinates are normalized to `[0, 1]`, model output is independent of
screenshot resolution. Frames are downscaled to `max_width` for the vision
call, but actions resolve against the **full-resolution display dimensions**
(`original_width x original_height`, falling back to the frame size) with
half-up rounding: `floor(x * (width - 1) + 0.5)`. That keeps a live or dry-run
click at normalized `(0.5, 0.5)` at the center of a 1920 x 1080 screen (pixel
`(960, 540)`) even though the model was shown a 1280 x 720 frame. Dry-run, live
execution, and replay all use the same math.

## Planner and fast path

sayclick splits cognition into two roles that share one backend and can use
different models.

### Planner (called once)

Input: goal plus the initial screenshot. Output: a JSON object validated by
`parse_plan`:

```json
{
  "goal": "restated goal (<= 500 chars)",
  "summary": "one-sentence approach (<= 500 chars)",
  "success_criteria": ["observable check", "at most 10 items, 300 chars each"],
  "steps": [
    {"intent": "short imperative milestone (<= 300 chars)",
     "hint": {"action": "click", "x": 0.42, "y": 0.36, "button": "left", "clicks": 1}}
  ]
}
```

- `steps` must contain between 1 and `max_plan_steps` (default 8) entries.
- `hint` is optional and must itself pass action validation (without `done`).
  Hints are passed to the fast path explicitly labeled as "suggestion only;
  trust the screenshot".
- The prompt tells the planner to prefer the fewest safe steps, never plan
  destructive, financial, credential, or irreversible actions unless the goal
  requires them, never type secrets, and to return a trivial `wait` step when
  the goal already looks satisfied so the fast path can make the final call.
- In `sayclick plan "..."` the same planner runs text-only with no image, which
  is a cheap way to test a backend and model's JSON discipline.

### Fast path (called every tick)

Input: the goal, plan summary, success criteria, either the current milestone
(intent, hint, micro-attempt number) or a final-verification instruction, the
previous action result string, and a fresh screenshot. Output: exactly one
action validated by `parse_decision`:

```json
{
  "action": "click",
  "x": 0.42, "y": 0.36, "button": "left", "clicks": 1,
  "reason": "The Invoices folder icon is visible in the file list; opening it is the next step.",
  "step_complete": true
}
```

- `reason` is mandatory (non-empty, at most 500 characters) for every
  fast-path decision, including `done`.
- `done` is only allowed from the fast path, never in a plan hint, and the
  prompt only permits it when the goal is visibly satisfied on the latest frame.
- `step_complete: true` advances the plan; `false` keeps the current milestone
  and consumes one micro-step from the per-step budget.
- The final-verification turn asks for `done` or one corrective action and tells
  the model to set `step_complete: false` with `done`.

### Why two models

- **Cost and latency.** The expensive model thinks once; a cheap, fast vision
  model handles the many grounded decisions.
- **Small-model friendliness.** "Pick one next action for this milestone from
  this screenshot" is a far easier task than planning an entire desktop task,
  so 3B-class local models can drive the loop while a 7B or frontier model
  plans.
- **Shared protocol.** Both roles use the same `Backend.complete(ChatRequest)`
  interface, so any backend supports both; only the model ID differs.

### Trade-offs to know

- The planner sees only the first frame. If the screen changes shape mid-task
  (a dialog appears, a page redirects), the plan is not rewritten; the fast
  path absorbs it using hints-as-suggestions and the `step_complete` signal.
- Requests are stateless. The fast path does not receive a conversation history,
  only the previous action result and fresh frame. It cannot remember something
  it saw three ticks ago unless it is in the plan text.
- A plan that is wrong at the milestone level is expensive to escape: the fast
  path can only mark milestones complete or spend its micro budget. The run then
  ends as `stalled`, and you refine the goal. Dry-run first is how you catch
  this for free.

### JSON extraction and repair

`parsing.extract_json_object` accepts plain JSON, fenced code blocks, and JSON
embedded in prose. It scans for balanced braces while respecting strings and
escapes, rejects non-standard constants (`NaN`, `Infinity`), rejects top-level
arrays, and returns the first decodable object. Schema validation then applies
the strict rules above.

If parsing or validation fails, `complete_json` sends a text-only repair turn
containing the original request (clipped), the previous output (clipped), the
validation error, and the schema hint. It retries up to `max_retries` times
(default 2, so 3 attempts total) and records a `model_repair` event for each
repair. If all attempts fail it raises `ModelFormatError` with the raw output
attached. The same value `max_retries` also controls transport retries in
`HttpClient`, so one setting covers both kinds of flakiness.

## Action schema and validation

All coordinates in model output are normalized floats in `[0.0, 1.0]` relative
to the display; `actions.parse_action` enforces:

| Action | Fields | Limits |
| --- | --- | --- |
| `move` | `x`, `y` | Both required, in `[0, 1]` |
| `click` | `x`, `y`, `button`, `clicks` | `button` ∈ `left`, `right`, `middle`; `clicks` integer 1–3 |
| `scroll` | `x`, `y`, `direction`, `amount` | `direction` ∈ `up`, `down`; `amount` integer 1–20 |
| `wait` | `seconds` | 0.05–30 |
| `type` | `text` | Non-empty, at most 2000 characters |
| `key` | `key` | Non-empty, at most 64 characters, no control characters; combo like `ctrl+shift+t` |
| `done` | — | Fast path only |

Shared fields: optional `reason` (max 500 characters; mandatory on fast-path
decisions) and `step_complete` (boolean).

`resolve_pixel(action, frame_width, frame_height)` runs immediately before
execution and in the same way during dry-run and replay:

```text
px = floor(x * (width - 1) + 0.5)
py = floor(y * (height - 1) + 0.5)
```

Here `width` and `height` are the full-resolution display dimensions carried by
the observation (`original_width x original_height`, or the frame size when the
frame was not downscaled). The model itself saw the downscaled frame, but
normalized coordinates map to the real display so live clicks do not drift when
`max_width` is smaller than the screen. The result is checked to be inside
`[0, width - 1] x [0, height - 1]`, so a model can never click outside the
display. Out-of-range values are rejected during parsing as schema errors,
which triggers the repair loop instead of clipping.

Key combos are parsed by `executor.parse_key_combo`: tokens are split on `+`,
lowercased, and normalized through an alias table (`control` → `ctrl`,
`escape` → `esc`, `return` → `enter`, `del` → `delete`, `cmd`/`command`/`super`/
`meta` → `win`, `pgup` → `pageup`, arrows, function keys, and so on). The
`pyautogui` and `pynput` drivers require every token before the last to be a
modifier (`ctrl`, `shift`, `alt`, `win`); the Windows `SendInput` driver can
hold any mapped key.

## Action executor and kill switch

`ActionExecutor.execute(action, frame_w, frame_h)` has two paths.

**Dry-run** (`dry_run=True`): resolve pixels, build the description, return
`ExecutionResult(status="dry_run", detail="would ...", pixels=..., driver="dry-run")`.
It never imports or initializes a live driver. The agent records the result and
continues exactly as in a live run.

**Live** (`dry_run=False`):

1. Resolve pixels and describe the action.
2. Poll the kill switch. If it is already triggered, return
   `status="killed"` without doing anything.
3. Lazily select a driver on first use, preferring:
   - `pyautogui` (`PyAutoGuiDriver`): `FAILSAFE = True`, `PAUSE = 0.05`,
     `moveTo`/`click`/`scroll`/`write`/`hotkey`; newlines and tabs in typed text
     become `enter` and `tab` presses.
   - `pynput` (`PynputDriver`): cross-platform low-level controllers; `win`
     maps to the platform `cmd` key; typing uses `keyboard.Controller.type`.
   - `windows-sendinput` (`WindowsSendInputDriver`, Windows only): pure
     `ctypes` `SendInput`. Absolute mouse coordinates are scaled to 0–65535
     against the primary display; text is sent as UTF-16 code units with
     `KEYEVENTF_UNICODE`, which handles non-ASCII characters; large inputs are
     sent in batches of whole characters (roughly 128 events per call, never
     splitting a UTF-16 surrogate pair); scroll uses wheel deltas of
     `amount * 120`.
   - If none is available, `MissingDependencyError` explains how to install the
     `desktop` extra or use dry-run/mock.
4. For `wait`, sleep in slices of `wait_poll_s` (50 ms) while polling the kill
   switch; a trigger during a wait returns `status="killed"` with a detail
   saying how much of the wait had been requested.
5. Otherwise call the driver method, translate unexpected exceptions into
   `ExecutorError`, then sleep `settle_ms` (not for `wait`) and return
   `status="executed"` with driver name and duration.

**Kill switch** (`safety.KillSwitch`): a thread-safe latch configured by
`kill_switch` (default `esc`). In live mode the agent creates and starts one
with `enabled=True`:

- If `pynput` is importable, a global `keyboard.Listener` watches for the key
  (`driver="pynput-listener"`), which works on Windows, macOS, and Linux/X11.
- Otherwise on Windows it uses `driver="win32-poll"` and checks
  `GetAsyncKeyState(vk) & 0x8000` each time `poll()` is called.
- If neither is available it degrades to `driver="interrupt-only"`: Ctrl+C
  still stops the run.
- `Agent` polls the switch at the top of every tick; `ActionExecutor` polls it
  before every action and during waits. The listener is always stopped and the
  trace closed in a `finally` block.

**What the executor does not do:** no elevation, no UAC or sudo bypass, no
clipboard access, no drag-and-drop, no file APIs, no shell commands, no
interactive confirmation prompt. The only way an action runs is as a validated
JSON action object from the fast-path model. See
[Known limitations](#known-limitations) for what that implies for safety.

## Trace format and replay

Every run writes JSON Lines, one JSON object per event, flushed immediately so a
crashed or killed run leaves a readable trace. The default path is
`<trace_dir>/run-<UTC yyyymmdd-HHMMSS>-<6 hex>.jsonl` (default directory
`traces/`); `--trace PATH` overrides it. Every event has `type` and an ISO-8601
UTC `ts`.

| Event `type` | When | Key fields |
| --- | --- | --- |
| `run_start` | First line, always | `version`, `goal`, `backend`, `dry_run`, `mode`, `planner_model`, `fast_model`, `max_steps`, `config_path` |
| `frame` | Once for the initial observation | `stage: "initial"`, `width`, `height`, `source`, `media_type`, `bytes`, `original_width`, `original_height` |
| `plan` | After planning | `goal`, `summary`, `success_criteria`, `steps[{index, intent, hint}]` |
| `decision` | Every tick | `phase` (`step` or `final_check`), `step_index`, `total_steps`, `step_intent`, `micro_attempt`, `frame{width, height, source}`, `action` (with `reason`, `step_complete`) |
| `action` | After execution or simulation | `step_index`, `finalizing`, `action`, `status` (`dry_run`, `executed`, `killed`), `pixels`, `frame`, `detail`, `driver`, `duration_ms` |
| `model_repair` | Each JSON repair turn | `label` (`planner` or `fast-path`), `attempt`, `max_attempts`, `error`, `raw_preview` |
| `warning` | Non-fatal problems | `code` (for example `screen_unavailable_fallback`), `stage`, `message` |
| `error` | A fatal exception ended the run | `code` (exception class name), `message` |
| `finish` | Last line on every path | `status`, `actions_executed`, `steps_completed`, `elapsed_ms`, `trace`, optional `message` |

Abridged example from a real mock run:

```json
{"type": "run_start", "version": 1, "goal": "Open the demo folder and verify the results", "backend": "mock", "dry_run": true, "mode": "mock", "planner_model": "mock-planner", "fast_model": "mock-fast", "max_steps": 12, "config_path": null, "ts": "2026-12-25T03:42:54.100Z"}
{"type": "frame", "stage": "initial", "width": 960, "height": 540, "source": "synthetic", "media_type": "image/png", "bytes": 13870, "original_width": 960, "original_height": 540, "ts": "2026-12-25T03:42:54.110Z"}
{"type": "plan", "goal": "Open the demo folder and verify the results", "summary": "Simulated 3-step desktop task (mock backend, dry-run only).", "success_criteria": ["Three simulated actions are recorded with validated coordinates.", "No real screen, mouse, or keyboard input is touched."], "steps": [{"index": 0, "intent": "Hover the demo folder icon", "hint": {"action": "move", "x": 0.42, "y": 0.36}}, {"index": 1, "intent": "Click the demo folder icon", "hint": {"action": "click", "x": 0.42, "y": 0.36, "button": "left", "clicks": 1}}, {"index": 2, "intent": "Scroll the file list to verify the result", "hint": {"action": "scroll", "x": 0.55, "y": 0.62, "direction": "down", "amount": 3}}], "ts": "2026-12-25T03:42:54.112Z"}
{"type": "decision", "phase": "step", "step_index": 0, "total_steps": 3, "step_intent": "Hover the demo folder icon", "micro_attempt": 1, "frame": {"width": 960, "height": 540, "source": "synthetic"}, "action": {"action": "move", "x": 0.42, "y": 0.36, "reason": "Simulated fast-path: move advances step 1 (Hover the demo folder icon).", "step_complete": true}, "ts": "2026-12-25T03:42:54.121Z"}
{"type": "action", "step_index": 0, "finalizing": false, "action": {"action": "move", "x": 0.42, "y": 0.36, "reason": "Simulated fast-path: move advances step 1 (Hover the demo folder icon).", "step_complete": true}, "status": "dry_run", "pixels": [403, 194], "frame": {"width": 960, "height": 540, "source": "synthetic"}, "detail": "would move pointer to (0.42, 0.36) -> pixel (403, 194)", "driver": "dry-run", "duration_ms": 0.0, "ts": "2026-12-25T03:42:54.121Z"}
{"type": "finish", "status": "completed", "actions_executed": 3, "steps_completed": 3, "elapsed_ms": 375.0, "trace": "traces/run-20261225-034254-8281eb.jsonl", "ts": "2026-12-25T03:42:54.475Z"}
```

What traces do and do not contain:

- They contain **goal text, plans, model reasons, every action parameter
  including text passed to `type`, pixel targets, frame metadata, and error
  messages**. They do **not** contain screenshot bytes, API keys, or raw HTTP
  headers. Raw model output appears only as a clipped `raw_preview` on
  `model_repair` events.
- When a frame was downscaled, `frame` on `decision` and `action` events carries
  the full-resolution `width`/`height` used for pixel resolution plus
  `capture_width`/`capture_height` describing the image the model actually saw.
- Because typed text and goals are recorded, treat traces as sensitive. Redact
  them before attaching one to an issue.

**Replay** (`sayclick replay TRACE [--json]`) never touches the model or the
desktop. `load_trace` requires the first event to be `run_start`, parses every
`action` event with the same schema and limits as live runs, resolves each
action's pixels against the frame dimensions recorded on that event (falling
back to the run-level frame if present), and rejects out-of-bounds coordinates.
`replay_trace` marks actions whose recorded status was `dry_run` or `executed`
as `would <description>` and skips any other status with a reason. The output
ends with `Replay OK - N action(s) validated as dry-run, M skipped. Nothing was
executed.`

## Failure modes

| Failure | Detected by | Behavior | Exit code |
| --- | --- | --- | --- |
| Missing API key for a remote backend | `create_backend` before any capture or trace | `BackendAuthError` with the variable name to set | 2 |
| Key rejected (HTTP 401/403) | `HttpClient` | Not retried; `BackendAuthError`; key never echoed | 2 |
| Rate limit (429), 408/409/425, 5xx, network error, timeout | `HttpClient` | Retried up to `max_retries` with exponential backoff (0.25 s, 0.5 s); then `BackendError` | 2 |
| Malformed or invalid JSON from the model | `parsing.complete_json` | Up to `max_retries` text-only repair turns, each recorded as `model_repair`; then `ModelFormatError` | 2 |
| Action with missing or out-of-range fields | `parse_action` during the parse step | Treated as a schema error and sent to the repair loop | 2 if unrepaired |
| Coordinate outside the display bounds | `resolve_pixel` before execution and during replay | `ActionValidationError`; nothing is executed | 2 |
| No screen capture available (live) | `capture_screen` | `ScreenUnavailableError`, `error` + `finish(error)` events | 2 |
| No screen capture available (dry-run/mock) | `Agent._observe` | `warning` event, synthetic 960 x 540 frame, run continues | — |
| No live input driver installed | `select_live_driver` on first live action | `MissingDependencyError` naming the `desktop` extra | 2 |
| Input driver throws | `ActionExecutor.execute` | Wrapped as `ExecutorError`; run ends | 2 |
| Fast path spends its per-milestone micro budget | `Agent.run` stall check | `status: "stalled"`, `finish` event explains which step | 1 |
| Overall action budget reached before `done` | `Agent.run` budget check | `status: "budget_exhausted"` | 1 |
| Kill switch fires | `KillSwitch.poll` at tick top, before actions, during waits | `status: "killed"`; any action in flight returns `status: "killed"` and is not executed | 3 |
| Ctrl+C | `KeyboardInterrupt` in `Agent.run` | `finish` with status `killed`, re-raise; CLI prints interrupted | 130 |
| Trace cannot be opened or written | `TraceWriter` | `TraceError`; the CLI prints it | 2 |
| Backend returns non-JSON HTTP body or wrong shape | `HttpClient` / backend adapters | `BackendError` with the URL or missing field | 2 |
| Stale or wrong cached plan | No automatic detection | The run may stall or wander; dry-run review and clear goals are the mitigation | — |
| Prompt-injected instructions on screen | Not fully detectable | Model-level instruction to treat screen text as data, plus dry-run review and kill switch; see `SECURITY.md` | — |

Status-to-exit-code mapping in `cli.py`: `completed` → 0, `budget_exhausted` and
`stalled` → 1 (incomplete), `error` and configuration errors → 2, `killed` → 3,
`KeyboardInterrupt` → 130. `sayclick doctor` returns 0 when no check fails and 1
when any check is in `fail` state.

## Known limitations

These are real gaps in 0.1.0, listed so nobody has to discover them the hard way:

- **Primary display only.** Capture and input both target the primary monitor;
  see FAQ question 10.
- **No click-level confirmation.** High-risk actions are discouraged in prompts
  and surfaced by dry-run, but the executor has no interactive "approve this
  click" gate. Live runs are "you watch and hold Esc".
- **No pointer-takeover pause.** Moving the mouse does not automatically pause
  the agent; press Esc or Ctrl+C.
- **No drag action.** The schema supports move, click (1–3), scroll, wait, type,
  and key. Drag-and-drop tasks need a different approach today.
- **Stateless decisions.** No frame or conversation history beyond the previous
  action result.
- **No masking.** Frames are sent as captured; nothing blanks password managers
  or secret fields automatically.
- **Platform edges.** No Wayland input, no native capture outside Pillow on
  macOS/Linux, and pyautogui/pynput are required for live control on those
  platforms.
- **Voice is press-length, not streaming.** `sayclick voice` records a fixed
  window (`--seconds`, default 5) and transcribes it locally before planning.
- **No MCP server or daemon.** sayclick is a CLI process per task.

## Extension points

- **New backend:** subclass `backends.base.Backend`, implement `complete(request)`
  to translate `ChatRequest` (system, user, model, optional `image` frame,
  `max_tokens`) into your provider's payload and return the raw text. Register
  it in `backends/__init__.py` and `SUPPORTED_BACKENDS` / `DEFAULT_MODELS` in
  `config.py`.
- **New capture backend:** add a function to `screen._CAPTURE_IMPLS` that
  returns a `ScreenFrame`; it will be picked up by `capture_screen`.
- **New input driver:** implement the `LiveDriver` methods (`move`, `click`,
  `scroll`, `type_text`, `press_key`) and add it to `select_live_driver` in
  preference order.
- **New action:** extend `parse_action` limits in `actions.py`, add execution in
  `executor.py` and `LiveDriver` implementations, and document it in the planner
  and fast-path schema hints in `prompts.py`. Update `describe_action` so dry-run
  and replay render it.
- **Tests:** the suite under `tests/` is pure pytest with injected fake
  backends, captures, drivers, clocks, and sleepers, so it runs offline without
  a display, microphone, or API key.
