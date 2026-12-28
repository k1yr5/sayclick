<div align="center">

<img src="assets/banner.svg" alt="sayclick - Say it. It clicks." width="820">

# sayclick

### Say it. It clicks.

**Open-source voice + screen computer-use agent that works with any model.**

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Runtime](https://img.shields.io/badge/runtime-stdlib--first-2ea44f)](#install)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC)](tests/)
[![Backends](https://img.shields.io/badge/backends-OpenAI%20%7C%20Anthropic%20%7C%20Ollama%20%7C%20Mock-6f42c1)](#backends)

[Quickstart](#30-second-quickstart-mock-mode) · [Backends](#backends) · [Architecture](#architecture) · [Safety](#safety-is-a-feature-not-a-footnote) · [Docs & recipes](#docs-recipes-and-assets) · [Roadmap](#roadmap) · [Contributing](CONTRIBUTING.md)

</div>

---

<!--
DEMO_GIF_PLACEHOLDER
Record a ~10 second terminal GIF of the mock quickstart, save it as docs/demo.gif,
then replace this block with:
  <img src="docs/demo.gif" alt="sayclick mock dry-run demo" width="760">
-->

> **Demo placeholder — `docs/demo.gif` to be recorded at launch**
>
> ```
> $ sayclick run "Open the demo folder and verify the three files" --mock
> [start] backend=mock | mode=mock | dry-run=yes | planner=mock-planner | fast=mock-fast
> [frame] 960x540 via synthetic (13.5 KB, image/png)
> [plan] 3 step(s) - Simulated 3-step desktop task (mock backend, dry-run only).
>   1. Hover the demo folder icon  [hint: move (0.42, 0.36)]
>   2. Click the demo folder icon  [hint: click left (0.42, 0.36)]
>   3. Scroll the file list to verify the result  [hint: scroll down 3 (0.55, 0.62)]
> [step 1/3] decide: move (0.42, 0.36) - Simulated fast-path: move advances step 1 ...
> [DRY-RUN] would move pointer to (0.42, 0.36) -> pixel (403, 194)
> [step 2/3] decide: click left (0.42, 0.36) - ...
> [DRY-RUN] would click left at (0.42, 0.36) -> pixel (403, 194)
> [step 3/3] decide: scroll down 3 (0.55, 0.62) - ...
> [DRY-RUN] would scroll down 3 at (0.55, 0.62) -> pixel (527, 334)
> [final check] fast-path -> done - All planned steps are complete; simulated goal satisfied.
> [finish] completed - 3 action(s), 3 step(s), 0.38s | trace: traces/run-20261225-034118-ab12cd.jsonl
> ```

`sayclick` turns a spoken or typed goal into one tiny, validated action at a time on your
real screen. It pairs a **planner model** (goals → bounded JSON plan) with a cheap,
vision-capable **fast-path model** (screenshot → one micro-action: `move`, `click`,
`scroll`, `wait`, `type`, `key`, or `done`). Point it at an OpenAI-compatible endpoint,
Anthropic, local Ollama, or the offline **mock** backend — or bring your own backend in
about 40 lines.

It is dry-run first, trace everything, and is designed to be readable in an afternoon.

## Why now

Two curves crossed in December 2026:

- **The freefall/opensky wave.** Inference prices are in freefall and open routing lets
  one loop talk to any provider or a local model. A two-tier setup — a stronger planner
  for goals and a cheap vision model for clicks — is now affordable for everyone, not just
  labs.
- **Voice + screen agents are the #1 trending repo category on GitHub.** People don't
  want another chat box; they want software that looks at the screen, understands "open
  the demo folder", and does it.

Most computer-use projects are either locked to one vendor, require a cloud key to see
the first output, or click first and ask questions never. `sayclick` is the small,
hackable, **any-model, dry-run-first** agent built for this moment:

- **No key, no display, no mouse movement to try it.** `--mock` runs a deterministic
  3-step simulation against a synthetic frame, writes a real trace, and touches nothing.
- **Any model, or none.** OpenAI-compatible, Anthropic, Ollama, or mock behind one
  `Backend` interface. Runtime has **zero required dependencies**.
- **Safe by construction.** Dry-run is the default. Live input needs an explicit opt-in,
  every action is bounds-checked, `Esc` is a kill switch, and a step budget ends runaway
  loops.
- **Observable.** Streamed transcript, machine-readable JSONL traces, decision reasons,
  and a deterministic `replay` that re-validates every action without executing it.

## What you get

| Feature | Behavior |
| --- | --- |
| Two-tier model loop | Planner makes milestones; cheap fast-path model looks at each downscaled frame and picks one micro-action with a mandatory `reason` and `step_complete` flag. |
| Any backend | `openai` (any OpenAI-compatible base URL), `anthropic`, `ollama` (native `/api/chat`), `mock`. |
| Voice input (optional) | `sayclick voice` records a short clip and transcribes it **locally** with `faster-whisper`; no speech cloud required. |
| Screen perception | Downscale to ≤ `max_width`, JPEG via Pillow or pure-stdlib PNG via Windows GDI; normalized coordinates mapped to full-resolution screen pixels. |
| Safe executor | Dry-run simulation or live input via `pyautogui`, `pynput`, or pure-ctypes Windows `SendInput`. |
| Kill switch & budgets | `Esc` by default (pynput global listener, or Windows `GetAsyncKeyState` polling with no extras), `max_steps`, and per-milestone micro-action caps. |
| Robust model output | Extract JSON from prose/fences, validate schema and bounds, retry with a targeted repair prompt, and fail with one clean error if the model still misbehaves. |
| Traces & replay | Every run writes JSONL (`run_start`, `frame`, `plan`, `decision`, `action`, `model_repair`, `warning`, `error`, `finish`). `sayclick replay` re-enacts it as a validated dry-run. |
| Doctor | `sayclick doctor` checks Python, config, model/API-key setup, screen capture, audio input, live input driver, and optional voice extras. |

## 30-second quickstart (mock mode)

You need Python 3.10 or newer. No API key, no display, no microphone, no mouse movement.

```bash
git clone https://github.com/k1yr5/sayclick.git sayclick
cd sayclick
python -m pip install -e .

# 1) Run the deterministic 3-step simulation (always dry-run)
sayclick run "Open the demo folder and verify the three files" --mock

# 2) Replay the trace it just wrote (pure validation, nothing executes)
sayclick replay traces/<newest-run>.jsonl

# 3) Ask for a text-only plan and inspect the JSON
sayclick plan "Open the demo folder and verify the three files" --mock --json

# 4) Check your environment
sayclick doctor
```

Zero-install alternative from the repo root:

```bash
# macOS / Linux
PYTHONPATH=src python -m sayclick run "Open the demo folder" --mock

# Windows PowerShell
$env:PYTHONPATH = "src"; python -m sayclick run "Open the demo folder" --mock
```

A committed example trace is included:

```bash
sayclick replay examples/mock-trace.jsonl
```

Expected mock output includes three `[DRY-RUN]` lines with both normalized coordinates
and validated pixel targets, a final `[final check] fast-path -> done`, and
`[finish] completed - 3 action(s), 3 step(s)`. The mock backend never captures your real
screen, never calls the network, and is **always** forced to dry-run — even if you pass
`--live`.

## Install

```bash
# From PyPI (once published)
pip install sayclick

# From a checkout
pip install -e .
```

Optional extras (all listed in `pyproject.toml`):

| Extra | Installs | Why |
| --- | --- | --- |
| *(none)* | nothing | Core CLI, mock backend, dry-run, trace/replay, all HTTP model backends, pure-stdlib Windows GDI capture + `SendInput` live input. |
| `desktop` | `pillow`, `pyautogui`, `pynput` | Higher-quality JPEG capture via Pillow and cross-platform live input. Recommended on macOS/Linux and nice on Windows. |
| `voice` | `sounddevice`, `faster-whisper` | Local microphone recording + speech-to-text for `sayclick voice`. First transcription downloads the Whisper model locally. |
| `dev` | `pytest` | Test suite only. |
| `all` | everything above | Batteries included. |

```bash
pip install -e ".[desktop]"      # recommended for live use
pip install -e ".[voice]"        # optional spoken goals
pip install -e ".[dev]"          # running tests
```

Platform notes:

- **Windows:** works without extras. Capture uses Pillow if present, else pure-ctypes GDI
  (`BitBlt` + `GetDIBits` → PNG); live input uses `pyautogui`, then `pynput`, then
  pure-ctypes `SendInput` including Unicode typing; the `Esc` kill switch polls
  `GetAsyncKeyState` if pynput is absent. `doctor` queries `winmm` for microphones.
- **macOS / Linux:** for live capture and input install `.[desktop]` (and grant Screen
  Recording / Accessibility permissions where the OS requires them). On Linux, Pillow's
  `ImageGrab` needs a working display backend (X11/XWayland; no native Wayland portal yet).
  Without a live driver, live mode fails cleanly with an install hint; dry-run still works
  (synthetic frame fallback if capture is unavailable).
- **Headless servers / CI:** use `--mock` for the full loop and tests; `--dry-run` with a
  real backend falls back to a synthetic frame with a `warning` event if capture fails.
- **Voice device probing:** Windows (`winmm`) and Linux (ALSA) are probed directly; macOS
  probing is inconclusive in stdlib mode, so `sayclick voice` lets PortAudio report device
  errors itself.

## Using a real model

```bash
cp sayclick.example.toml sayclick.toml     # optional; edit backend and models
export OPENAI_API_KEY="..."                # PowerShell: $env:OPENAI_API_KEY = "..."

sayclick doctor                            # verify config, key presence, screen, audio, driver
sayclick plan "Summarize the visible page" # text-only plan, no screen capture, no execution
sayclick run "Summarize the visible page" --dry-run   # capture + real model calls, no input
sayclick run "Summarize the visible page" --live      # actually move/click/type; keep Esc ready
```

`dry_run` defaults to `true` in `sayclick.toml` and in built-in config. Live actuation is
always opt-in:

- `--live` (or `SAYCLICK_DRY_RUN=false`) enables real input for real backends.
- `--dry-run` forces preview mode even if config says `dry_run = false`.
- `--mock` (or `--backend mock`) forces the mock backend, which is **always** dry-run.
- `--dry-run` and `--live` are mutually exclusive; `--mock` with a different `--backend`
  is a clean usage error.

Exit codes: `0` success, `1` doctor failures or an incomplete run
(`budget_exhausted`/`stalled`), `2` handled errors (config, missing key, backend, bad
trace, model JSON after repairs, missing dependency), `3` stopped by kill switch, `130`
Ctrl+C.

### Spoken goals (optional, local transcription)

```bash
pip install -e ".[voice]"
sayclick voice --seconds 5 --mock        # speak; see transcript; then the mock dry-run
sayclick voice --seconds 7 --dry-run     # local transcript becomes a dry-run goal
```

`sayclick voice` records a fixed-length clip with `sounddevice`, transcribes it locally
with `faster-whisper` on CPU (`int8`), prints `[voice] Heard: "..."`, then runs the exact
same agent loop. Missing extras produce an install hint; a missing microphone or empty
speech produces a clean error, never a traceback. No audio or transcript is sent to a
speech API — only the transcript becomes the goal sent to your configured model backend.

## Backends

Select with `--backend <name>` (or `--mock`), `[model] backend` in `sayclick.toml`, or
`SAYCLICK_BACKEND`. Planner and fast-path models can be overridden independently with
`SAYCLICK_PLANNER_MODEL` / `SAYCLICK_FAST_MODEL` or `[model] planner` / `fast`.

| Backend | Base URL default | Override base URL with | API key env (fallback `SAYCLICK_API_KEY`) | Default planner / fast models | Transport |
| --- | --- | --- | --- | --- | --- |
| `openai` | `https://api.openai.com/v1` | `SAYCLICK_OPENAI_BASE_URL` | `OPENAI_API_KEY` | `gpt-4.1-mini` / `gpt-4.1-nano` | `POST {base}/chat/completions`, images as `data:` URLs |
| `anthropic` | `https://api.anthropic.com` | `SAYCLICK_ANTHROPIC_BASE_URL` | `ANTHROPIC_API_KEY` | `claude-sonnet-4-5` / `claude-haiku-4-5` | `POST {base}/v1/messages`, base64 image blocks |
| `ollama` | `http://127.0.0.1:11434` | `SAYCLICK_OLLAMA_BASE_URL` | none required (`OLLAMA_API_KEY` optional) | `qwen2.5vl:7b` / `qwen2.5vl:3b` | native `POST /api/chat`, `stream: false`, `format: "json"` |
| `mock` | *(offline)* | — | none | `mock-planner` / `mock-fast` | deterministic 3-step simulation, zero network, zero input |

Notes:

- **Model names are defaults, not endorsements.** Providers rename models often. Set
  planner/fast names to vision-capable models your account or local Ollama install
  actually has. Both tiers need image input for real runs (`plan` is text-only and works
  with any chat model).
- **OpenAI-compatible means *any* endpoint:** vLLM, LM Studio, llama.cpp server, a
  gateway, or a local router — set `SAYCLICK_OPENAI_BASE_URL` (usually ending in `/v1`).
  A loopback base URL (`localhost`, `127.0.0.1`, `::1`) needs no API key; remote URLs
  require one.
- **`SAYCLICK_API_BASE_URL`** (alias `SAYCLICK_BASE_URL`) overrides the base URL for
  whichever backend is active and wins over provider-specific env vars. TOML
  `[model] base_url` does the same.
- **Ollama quick start:** `ollama pull qwen2.5vl:7b && ollama pull qwen2.5vl:3b`, then
  `sayclick run "..." --backend ollama --dry-run` (see `examples/sayclick.toml`).
- **Anthropic** base URLs are normalized automatically: `…`, `…/v1`, and
  `…/v1/messages` all hit `…/v1/messages`.
- **Mock is special:** the agent forces `dry-run`, `mode=mock`, and a synthetic 960×540
  frame even if `dry_run = false` or `--live` is passed. It is the reference backend for
  tests, demos, and CI.

## Configuration

Precedence is **built-in defaults < `sayclick.toml` < environment variables**. Config path
is resolved as `--config PATH` > `SAYCLICK_CONFIG` > `./sayclick.toml`. `doctor`, `run`,
`plan`, and `voice` accept `--config` before or after the subcommand. `replay` reads only
the trace, not a config file, and rejects `--config` after the subcommand. Unknown TOML sections/keys are clean errors, not
silently ignored. API keys never belong in `sayclick.toml`.

```toml
[model]
backend = "mock"                         # mock | openai | anthropic | ollama
# planner = "gpt-4.1-mini"               # optional overrides; defaults depend on backend
# fast = "gpt-4.1-nano"
openai_base_url = "https://api.openai.com/v1"
anthropic_base_url = "https://api.anthropic.com"
ollama_base_url = "http://127.0.0.1:11434"
# base_url = "http://127.0.0.1:8080/v1"  # generic override for the active backend

[hotkeys]
kill_switch = "esc"                      # esc, f1-f12, pause, scroll_lock, insert, home, end, page_up, page_down

[capture]
fps = 2.0                                # live capture/decision cadence
max_width = 1280                         # frames are downscaled to this width
jpeg_quality = 70                        # Pillow JPEG quality; GDI fallback encodes PNG

[agent]
max_steps = 12                           # executed-action budget (including waits, excluding done)
max_plan_steps = 8                       # planner step bound
micro_steps_per_plan_step = 3            # per-milestone fast-path micro-action bound
dry_run = true                           # SAFE DEFAULT: set false or pass --live to actuate
settle_ms = 250                          # pause after each live action
trace_dir = "traces"                     # JSONL traces, one file per run
request_timeout_s = 30.0                 # per model HTTP request
max_retries = 2                          # HTTP retries and JSON-repair retry count
```

A fully commented template lives at [`sayclick.example.toml`](sayclick.example.toml).
Environment variables (all optional):

| Environment variable | Overrides |
| --- | --- |
| `SAYCLICK_CONFIG` | Config file path (when `--config` is absent) |
| `SAYCLICK_BACKEND` | `model.backend` |
| `SAYCLICK_PLANNER_MODEL`, `SAYCLICK_FAST_MODEL` | `model.planner`, `model.fast` |
| `SAYCLICK_API_BASE_URL` (or `SAYCLICK_BASE_URL`) | Generic `model.base_url` |
| `SAYCLICK_OPENAI_BASE_URL`, `SAYCLICK_ANTHROPIC_BASE_URL`, `SAYCLICK_OLLAMA_BASE_URL` | Per-provider base URLs |
| `SAYCLICK_KILL_SWITCH` | `hotkeys.kill_switch` |
| `SAYCLICK_FPS`, `SAYCLICK_MAX_WIDTH`, `SAYCLICK_JPEG_QUALITY` | `[capture]` |
| `SAYCLICK_MAX_STEPS`, `SAYCLICK_MAX_PLAN_STEPS`, `SAYCLICK_MICRO_STEPS_PER_PLAN_STEP`, `SAYCLICK_DRY_RUN`, `SAYCLICK_SETTLE_MS`, `SAYCLICK_TRACE_DIR`, `SAYCLICK_REQUEST_TIMEOUT_S`, `SAYCLICK_MAX_RETRIES` | `[agent]` |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OLLAMA_API_KEY`, `SAYCLICK_API_KEY` | Credentials (provider-specific wins; `SAYCLICK_API_KEY` is the fallback) |

Booleans accept `1/true/yes/on` and `0/false/no/off`. Invalid values fail early with a
single `sayclick: error: ...` line. Python 3.10 has no `tomllib`; `sayclick` uses `tomli`
if installed and otherwise a bundled parser covering every config feature above.

## CLI reference

```text
sayclick [--config PATH] doctor
sayclick [--config PATH] run GOAL [--dry-run | --live] [--mock] [--backend BACKEND]
                                  [--max-steps N] [--trace PATH]
sayclick [--config PATH] plan GOAL [--mock] [--backend BACKEND] [--json]
sayclick replay TRACE [--json]
sayclick [--config PATH] voice [--seconds N] [--whisper-model NAME]
                                  [--dry-run | --live] [--mock] [--backend BACKEND]
                                  [--max-steps N] [--trace PATH]
sayclick --version
```

- **`doctor`** — prints `PASS`/`WARN`/`FAIL` lines for Python, config, model config
  (backend, models, base URL, key presence without ever showing the key), screen capture,
  audio input, live input driver, and optional voice extras. Exit `0` if no failures
  (warnings are fine for mock/dry-run), `1` if any `FAIL`.
- **`run`** — captures the screen, asks the planner for a plan, then streams every
  fast-path decision and executed (or dry-run) action until `done`, the kill switch, or a
  budget. Writes a trace and prints its path.
- **`plan`** — text-only. No screen capture, no execution, no trace; prints the bounded
  plan or JSON with `--json`.
- **`replay`** — deterministic dry-run of a recorded trace. Re-validates every recorded
  executed/dry-run action against the frame dimensions recorded in the trace, prints
  intended actions and pixel targets, skips killed/unknown-status actions, never calls a
  model or touches input. Malformed traces report the exact line number.
- **`voice`** — optional: record, transcribe locally, then run the transcript as the goal.
  With `--mock`, you can test the voice → goal → dry-run flow safely.

## Architecture

Two model tiers, one cheap tick:

```mermaid
flowchart TD
    goal["Goal: typed CLI argument or locally transcribed voice"] --> planner["Planner model: goal -> bounded JSON plan"]
    planner -->|"malformed JSON, bad coords, or missing fields"| repair["Repair prompt + retry (bounded)"]
    repair --> planner
    planner --> tick

    subgraph tick["Core loop: one tick per micro-action"]
        capture["1. Capture screen"] --> downscale["2. Downscale to max_width"]
        downscale --> perception["3. Perception adapter: base64/data URL + summary"]
        perception --> fastpath["4. Fast-path model: screenshot + current milestone -> ONE action"]
        fastpath --> validate{"5. Valid JSON + schema + normalized bounds?"}
        validate -->|"no"| repair_loop["Repair prompt + retry (bounded)"]
        repair_loop --> fastpath
        validate -->|"yes"| pixels["6. Resolve normalized coords to full-resolution pixels"]
        pixels --> executor["7. Action executor: dry-run simulate or live input"]
        executor --> checks{"8. done, kill switch, or budget hit?"}
        checks -->|"continue"| capture
    end

    checks -->|"done / stopped"| trace[("JSONL trace: run_start, frame, plan, decision, action, model_repair, warning, error, finish")]
    trace --> replay["sayclick replay: validated dry-run"]
```

What each piece does:

1. **Capture & downscale.** Pillow `ImageGrab` (JPEG) when installed, otherwise Windows
   GDI (PNG) with no dependencies. Frames are downscaled to `max_width` for cheap
   perception. The full-resolution `original_width × original_height` is kept.
2. **Perception adapter.** Base64/data-URL encoding plus a compact summary such as
   `1280x720 JPEG (downscaled from 1920x1080, 45.1 KB, source=pillow)`. Mock runs use a
   deterministic 960×540 synthetic frame; headless dry-runs fall back to it with a
   `warning` event.
3. **Planner model.** Receives the goal and the initial frame. Returns a JSON plan:
   `goal`, `summary`, `success_criteria`, and 1..`max_plan_steps` milestones, each with an
   `intent` and optional normalized action `hint`.
4. **Fast-path model.** Every tick gets a fresh frame, the current milestone, its hint
   (a suggestion, not a command), success criteria, and the previous action result. It
   returns exactly one action JSON with a mandatory `reason` and `step_complete` boolean.
   After all milestones it performs a final verification call and returns `done` only when
   the goal looks complete, otherwise one corrective micro-action.
5. **Schema + repair.** JSON is extracted from plain text, fenced blocks, or surrounding
   prose using a string-aware balanced-brace scanner. Unknown action types, missing or
   empty reasons, invalid buttons/amounts, non-normalized coordinates, etc. trigger a
   *repair prompt* containing the error, the bad output, and the schema hint — never a
   silent guess. Exhausted retries raise a clean `ModelFormatError` and record an `error`
   plus `finish` event in the trace.
6. **Bounds check & full-resolution mapping.** Models only ever emit normalized `[0, 1]`
   coordinates. Those map to validated pixel coordinates in the **full-resolution**
   coordinate space, so downscaling the frame for the model never shifts a live click.
   `replay` applies the same parser and math.
7. **Executor.** Dry-run returns `would <action> -> pixel (x, y)` without importing or
   initializing any live driver. Live prefers `pyautogui`, then `pynput`, then pure-ctypes
   Windows `SendInput`. The kill switch is polled before every action and inside `wait`.
8. **Loop control.** `max_steps` caps executed actions; `micro_steps_per_plan_step` stops
   a stalled milestone with status `stalled`; the live loop paces ticks at `fps`; dry-run
   and mock run immediately.

HTTP backends return raw model text only; all structured parsing and repair lives above
the transport, so a new provider needs just a `complete()` method. HTTP transport retries
`408/409/425/429/5xx` and network errors with exponential backoff, never retries `401/403`,
and reports errors without leaking keys.

### Trace format and replay

Each line is one JSON object with `type` and a UTC `ts`. Typical completed mock run:

```json
{"type": "run_start", "version": 1, "goal": "Open the demo folder", "backend": "mock", "dry_run": true, "mode": "mock", "planner_model": "mock-planner", "fast_model": "mock-fast", "max_steps": 12, "config_path": null, "ts": "..."}
{"type": "frame", "stage": "initial", "width": 960, "height": 540, "source": "synthetic", "media_type": "image/png", "bytes": 13870, "original_width": 960, "original_height": 540, "ts": "..."}
{"type": "plan", "goal": "...", "summary": "...", "success_criteria": ["..."], "steps": [{"index": 0, "intent": "...", "hint": {"action": "move", "x": 0.42, "y": 0.36}}], "ts": "..."}
{"type": "decision", "phase": "step", "step_index": 0, "total_steps": 3, "step_intent": "...", "micro_attempt": 1, "frame": {"width": 960, "height": 540, "source": "synthetic"}, "action": {"action": "move", "x": 0.42, "y": 0.36, "reason": "...", "step_complete": true}, "ts": "..."}
{"type": "action", "step_index": 0, "finalizing": false, "action": {...}, "status": "dry_run", "pixels": [403, 194], "frame": {"width": 960, "height": 540, "source": "synthetic"}, "detail": "would move pointer to (0.42, 0.36) -> pixel (403, 194)", "driver": "dry-run", "duration_ms": 0.0, "ts": "..."}
{"type": "finish", "status": "completed", "actions_executed": 3, "steps_completed": 3, "elapsed_ms": 380.0, "trace": "traces/run-....jsonl", "ts": "..."}
```

(Shown truncated for readability; actual files are strict one-object-per-line JSONL.)
Event types: `run_start`, `frame`, `plan`, `decision`, `action`, `model_repair`,
`warning`, `error`, `finish`. Action events carry both normalized coordinates and the
resolved pixel target, plus driver, status, and duration. Traces contain goals, action
text (including typed text), reasons, coordinates, model names, and timing — but **no
screenshots, raw frame bytes, or API keys**. Treat traces as potentially sensitive.

`sayclick replay TRACE` validates the first event is `run_start`, parses every action
with the same schema, checks frame dimensions, recomputes pixels, prints `DRY-RUN` lines
for statuses `dry_run`/`executed`, skips `killed`/unknown-status actions, and tolerates
incomplete or error-finished traces while reporting their recorded status. Line numbers
are included in every error.

## Safety is a feature, not a footnote

Giving a language model control of your mouse is not something to do casually. `sayclick`
bakes in several layers of restraint:

- **Dry-run is the default.** Out of the box `dry_run = true`. `--live` (or
  `SAYCLICK_DRY_RUN=false`) is an explicit decision. `--dry-run` always previews, and the
  mock backend can never actuate real input — even if asked to.
- **Dry-run validates everything except side effects.** It runs the real screen capture,
  real model calls, real schema/bounds validation, and real trace writing, then prints
  `would <action> -> pixel (x, y)` instead of touching the OS. It never initializes a live
  driver.
- **The kill switch is checked continuously.** `Esc` by default (configurable in
  `hotkeys.kill_switch`). With `pynput` installed it is a global listener; on Windows
  without extras it polls `GetAsyncKeyState`; Ctrl+C always works. It is checked before
  every action, during every `wait` in small slices, and between ticks. A killed run writes
  a `killed` action/finish trace.
- **Budgets stop runaway loops.** `max_steps` caps executed actions; `max_plan_steps`
  bounds plans; `micro_steps_per_plan_step` stops a milestone that never reports
  `step_complete`. Exhausting a budget is a clean, traceable stop, not an exception storm.
- **Coordinates are validated twice.** Schema validation requires finite normalized
  `[0, 1]` numbers; pixel resolution then checks the integer falls inside the frame.
  Out-of-bounds values from a model trigger repair, not clamping. The executor validates
  again immediately before dispatch.
- **Bounded, explainable model failures.** Invalid JSON, missing `reason`, out-of-bounds
  coordinates, and unsupported actions get a repair prompt with the exact error, up to
  `max_retries` times; then a single clean error with a trace. Every decision requires a
  natural-language reason, streamed live and stored in the trace.
- **No credential leakage.** Keys come only from env vars, stay out of `repr(config)`,
  traces, transcripts, and error messages, and are sent only as provider headers. The
  trace stores frame dimensions and byte counts, not images. Hosted backends do receive
  the downscaled screen frame during real runs and dry-runs with that backend; mock never
  sends anything; Ollama keeps frames on your machine.
- **Local voice.** Optional voice input uses `faster-whisper` on CPU; only the transcript
  becomes the goal. Missing audio devices/dependencies produce actionable errors.

Honest limits (alpha software):

- LLM agents can still misclick. Use `--live` first on a throwaway window, and use a VM
  or sandbox for settings, purchases, messaging, deletions, or anything irreversible.
- Prompts instruct models not to plan destructive or credential-related actions, but
  prompts are not a security boundary. Don't put secrets in goals.
- Capture currently targets the primary display; DPI scaling and multi-monitor virtual
  desktops need real-world testing. See the roadmap.
- Linux Wayland capture is not native yet; macOS needs Screen Recording/Accessibility
  grants. Windows SendInput is primary-monitor absolute.
- `type` uses pyautogui ASCII typing when pyautogui is the live driver; `pynput` and the
  Windows `SendInput` driver support Unicode.

## Tests

```bash
python -m pip install -e ".[dev]"
pytest -q
```

The suite covers config precedence and the Python 3.10 fallback TOML parser, JSON
extraction and repair retries for planner and fast-path models, action schema and pixel
bounds, dry-run/live executor paths with a fake driver, kill switch behavior, HTTP backend
request shapes/errors/retries against a localhost server, trace writing/loading/replay,
the full mock loop end-to-end, dry-run synthetic-frame fallback, budgets, CLI commands and
exit codes, doctor checks, audio probing, and injected voice recorders/transcribers.

It needs **no API key, no display, no microphone, no network beyond a localhost test
server**, and never moves your real mouse or presses real keys. Missing optional
dependencies are injected or monkeypatched. CI runs it on Linux (Python 3.10–3.14) and
Windows (Python 3.12), then smoke-tests `doctor`, `run --mock`, `replay`, and `plan --json`
in an environment with no credentials.

## Docs, recipes, and assets

This README is the front door. The repository also ships deeper engineering notes,
scenario recipes, and launch assets alongside the code:

| Where | What is inside |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Module-by-module engineering tour: loop, perception, two-tier prompting, JSON repair, action schema, executor, kill switch, trace format, failure modes, known limits, extension points. |
| [`docs/BACKENDS.md`](docs/BACKENDS.md) | Full environment/TOML reference, per-OS setup, and recipes for mock, local Ollama, OpenAI-compatible providers (OpenAI, DeepSeek, Qwen/Model Studio, LM Studio, vLLM, routers), and Anthropic, plus model pairings and troubleshooting. |
| [`docs/FAQ.md`](docs/FAQ.md) | Twelve pre-flight questions: what leaves your machine, local/offline operation, dry-run semantics, call cost, latency, models, platforms, permissions, kill switch, multi-monitor, DPI scaling, offline use. |
| [`docs/COMPARISON.md`](docs/COMPARISON.md) | Honest snapshot versus freefall, opensky, DeskDive, and a hand-written pyautogui script, with sources and a "where others are ahead" section. Competitor facts are point-in-time; verify before relying on them. |
| [`docs/SHOWCASE.md`](docs/SHOWCASE.md) | Five real-world scenario walkthroughs using the actual terminal line formats, with notes on where dry-run catches trouble and where a human stays in the loop. |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | A 45-second launch video shot list using Ollama, the mock run, dry-run, live run, and replay. |
| [`docs/PITCH.md`](docs/PITCH.md) | Taglines, 280-character blurbs, channel notes, and boilerplate for press or directory listings. |
| [`extras/recipes/`](extras/recipes/) | Six ready-to-paste scenario JSON files (browser research, form filling, spreadsheet cleanup, screenshot-to-notes, music DJ, desktop janitor) with `goal`, `steps_hint`, `safety_notes`, and `dry_run_first`. They are optional data, not executable code, and are not auto-loaded by sayclick. |
| [`assets/`](assets/) | SVG banner, logo, and social preview card (upload `assets/social-preview.svg` as the GitHub social preview). |
| [`launch/LAUNCH.md`](launch/LAUNCH.md) | Launch kit: Show HN title + body, seven-post X thread, r/LocalLLaMA and r/programming drafts, five alternative title hooks, and a reply kit. |
| [`CHANGELOG.md`](CHANGELOG.md), [`SECURITY.md`](SECURITY.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) | Release notes, threat model and reporting flow, and Contributor Covenant 2.1. `.github/` adds issue forms, a pull request template, and CI. |

If any supporting doc and this README ever disagree, the source and tests in `src/` and
`tests/` are authoritative. In particular, 0.1.0 has **no interactive confirmation
gate** — dry-run review, prompts, kill switch, and step budgets are the safeguards.

## Roadmap

- [ ] Wake-word / push-to-talk streaming voice input and optional spoken confirmations.
- [ ] Accessibility-tree (UIA/AX/AT-SPI) and DOM adapters alongside pixels for precision.
- [ ] Multi-monitor virtual-desktop coordinates, DPI-awareness, and native Wayland portal
      capture.
- [ ] `replay --live` with explicit interactive confirmation and trace-integrity hashes.
- [ ] Policy hooks: allow/deny lists, confirmation prompts for risky action classes, and
      spend/step limits enforced per session.
- [ ] Planner-driven replanning when a milestone stalls or an action fails repeatedly.
- [ ] Native Gemini, Bedrock, and OpenAI Responses API backends (the `Backend` interface is
      ready; PRs welcome).
- [ ] HTML trace viewer plus secret/PII redaction for goals and typed text.
- [ ] Sandboxed VM profiles and a small reproducible desktop benchmark.
- [ ] More desktop integration tests for Windows `SendInput`, pyautogui, and pynput paths.

Roadmap items are future work, not placeholders — everything shipped in `src/` today is
implemented and tested.

## Related

Two sibling tools from the same small, self-hosted toolkit:

- **[fleetdeck](https://github.com/k1yr5/fleetdeck)** — runs several coding-agent CLIs in parallel git worktrees, compares the results live and merges the winner.
- **[pocketagent](https://github.com/k1yr5/pocketagent)** — a tiny self-hosted server that puts Claude Code, Codex, OpenCode, Gemini CLI or any CLI agent on your phone over LAN or Tailscale.

## Star sayclick

If `sayclick` saves you a click, gives you a clean starting point for a computer-use agent,
or just makes you smile with a three-step mock demo — **star the repo** and share your
first trace. Stars help a small, open, any-model project stay visible in the December 2026
voice + screen wave.

Contributions are welcome: new backends, benchmarks, demo GIFs, docs, and bug reports.
Read [`CONTRIBUTING.md`](CONTRIBUTING.md) first.

## License

[MIT](LICENSE) © 2026 sayclick contributors. Use it, fork it, ship it.
