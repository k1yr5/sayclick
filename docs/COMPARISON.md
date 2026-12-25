# sayclick vs. the alternatives

The voice + screen agent space filled up fast in December 2026. This page puts
sayclick next to the three projects people most often mention — freefall,
opensky, and DeskDive — plus the original DIY option, a hand-written pyautogui
script. It is written to help you choose, not to win an argument, so it lists
where sayclick loses as clearly as where it wins.

## How to read this comparison

- **sayclick** facts describe version 0.1.0 in this repository and were checked
  against its source code.
- **Competitor** facts were compiled on **25 December 2026** from each
  project's public README, docs, and site (links at the end). These projects
  ship several times a week; a "not documented" entry means the feature was not
  described in the sources we read, not that it cannot exist. Verify anything
  that decides a purchase before you rely on it.
- **Performance numbers** quoted for competitors are their own published
  claims. We have not independently reproduced them, and we do not quote
  performance numbers for sayclick that we have not measured. Treat every
  millisecond figure as vendor-reported.
- Symbols: ✅ yes, ⚠️ partial or with caveats, ❌ no, "Not documented" means we
  could not confirm it either way.

## Snapshot

| | **sayclick 0.1.0** | **freefall** | **opensky** | **DeskDive** | **Raw pyautogui script** |
| --- | --- | --- | --- | --- | --- |
| What it is | Python CLI + library: a reference, hackable two-model computer-use agent | Native macOS menu-bar app + CLI brain for voice/screen control | Signed desktop app for non-terminal users | Native Rust desktop-control runtime + CLI/TUI + MCP server | Imperative Python automation you write yourself |
| License | MIT | MIT | MIT | MIT OR Apache-2.0 | BSD-3-Clause (PyAutoGUI) |
| Distribution | `pip install sayclick` (extras for desktop/voice) | DMG / one-line installer / MSI / AppImage | DMG / EXE / AppImage | Single binary, ~10–14 MB | `pip install pyautogui` plus your code |
| Platforms | Windows 11 first-class; macOS and Linux/X11 with `desktop` extra; no Wayland | macOS 14+ on Apple silicon; Windows and Linux preview | macOS (Apple silicon), Windows x64, Linux x64 | Linux (X11 and Wayland), macOS, Windows | Windows, macOS, Linux/X11 |
| Required runtime deps | None (stdlib); optional extras | Bundled app | Bundled app | None (single binary) | Python + PyAutoGUI (+ Pillow/scrot on Linux) |
| Voice input | Optional extra: fixed-length recording + local `faster-whisper` | Push-to-talk, optional full-duplex Live, local or cloud STT | Built-in local Whisper on Mac/Windows; live conversation optional | `speech` role: local Whisper or realtime providers | None |
| Model choice | OpenAI-compatible, Anthropic, native Ollama, offline mock | OpenAI, Anthropic, Gemini, OpenRouter, Ollama, LM Studio, vLLM, any OpenAI-compatible, ChatGPT plan via Codex CLI | ChatGPT sign-in, API keys (OpenAI, Google, OpenRouter, Vercel, DeepSeek, TrustedRouter), local Qwen3-VL 2B bundle, own Ollama/LM Studio/vLLM server | Any OpenAI-compatible endpoint, DeepSeek, Anthropic, Gemini, Ollama, Whisper; five swappable roles | No model |
| Typical user / audience | Developers, tinkerers, people who want a transparent Python base to adapt | Mac users who want the polished "talk, it clicks" app | Non-technical desktop users who want a setup wizard | Power users and coding-agent workflows that need a fast native motor layer | Programmers automating a known, stable UI |

## Capabilities

| Capability | **sayclick** | **freefall** | **opensky** | **DeskDive** | **pyautogui script** |
| --- | --- | --- | --- | --- | --- |
| Goal in natural language, typed or spoken | ✅ | ✅ | ✅ | ✅ | ❌ you write the steps |
| Planner + cheaper fast decision model | ✅ planner runs once; fast path picks one action per fresh screenshot | ✅ planner plus a fast decision model for bounded judgments | ⚠️ model proposes up to 8 steps, all checked before the first runs | ✅ five roles: `speech`, `brain`, `decide`, `motor`, `verify` | ❌ |
| Screen perception | ✅ one downscaled primary-display frame per call | ✅ change-gated screen stream, timestamped, Retina and multi-display aware, app exclusion | ✅ screenshots on demand or live screen conversation | ✅ low-latency capture (vendor claims < 6 ms), ROI, monitor selection, HUD excluded from frames | ❌ unless you add `screenshot()` + OCR yourself |
| Runs on screen without a model (built-in commands) | ❌ | ✅ scroll, tabs, zoom, press, open app, type, "again" | ✅ open app, scroll, click, type, press, label, screenshot, record, and more | ⚠️ local `decide`, `motor`, and `verify` roles run without a model; commands still need a brain | ✅ everything is your own code |
| Works on the app in front while you keep using the computer | ❌ it moves the real pointer | ✅ Background mode acts via Accessibility without moving your pointer | ❌ acts on the screen in front of you | ⚠️ overlay/HUD and `session` controls; background editing not documented | ❌ |
| Drag and drop | ❌ no drag action | ✅ `drag` command | ❌ not among its 14 actions | Not documented | ✅ `dragTo` / `mouseDown`+`moveTo` |
| Multi-monitor | ❌ primary display only | ✅ multi-display aware | ⚠️ works on the selected screen | ✅ `monitor_id` selection | ⚠️ DIY with Pillow `all_screens` and your own coordinate math |
| Wayland (Linux) | ❌ X11 only | ⚠️ Linux is in preview | ⚠️ AppImage available; Wayland specifics not documented | ✅ native X11 and Wayland support | ⚠️ depends on tools; X11 is the reliable path |
| Voice output (spoken replies) | ❌ | ✅ optional, on-device by default | ❌ not described | Not documented | ❌ |
| MCP server for other agents | ❌ | ✅ `freefall mcp` | ❌ | ✅ 6 desktop tools over JSON-RPC stdio; `connect` helpers for popular coding agents | ❌ |
| Python API you can embed | ✅ `Agent`, `Config`, `Backend`, `ActionExecutor`, `TraceWriter` | ⚠️ HTTP/WebSocket "brain server"; app is the client | ❌ | ⚠️ CLI with `--json`, MCP, ACP uplinks | ✅ it is Python |
| Local-only operation | ✅ Ollama or mock; local Whisper for voice | ✅ local models plus local STT | ✅ "Keep it on this Mac/PC" bundle (~1.9 GB) or own server | ✅ Ollama + local Whisper | ✅ |

## Safety and control

| Safety feature | **sayclick** | **freefall** | **opensky** | **DeskDive** | **pyautogui script** |
| --- | --- | --- | --- | --- | --- |
| Dry-run mode | ✅ **default**; mock is always dry-run | ✅ Dry-run mode in app; CLI stays dry-run unless `--live` | ⚠️ every proposed step is checked before the first runs; no separate dry-run simulator described | ❌ not described as a dry-run mode | ❌ unless you write one |
| Stops for confirmation before sending, deleting, paying, entering credentials | ❌ no interactive confirm gate in 0.1.0; prompts discourage those actions and dry-run lets you review first | ✅ asks before send, delete, pay, credentials, quitting apps, closing windows; some always ask | ✅ asks before anything that would cost you; 24-second timeout denies | ✅ risky actions wait for a physical local `Confirm` click that MCP clients cannot approve | ❌ |
| Emergency stop | ✅ `Esc` (configurable) or `Ctrl+C`; polled before every action and during waits | ✅ Esc twice within one second; Stop control | ✅ Stop button or say "Stop" | ✅ double Esc or HUD Stop; physical input pauses execution immediately | ⚠️ PyAutoGUI FAILSAFE (slam pointer into a corner) and `Ctrl+C` |
| Physical mouse/keyboard input pauses the agent | ❌ your input takes effect, but the agent does not auto-pause | ✅ your input wins in CLI, Drive, and Dry-run modes | ⚠️ the bar stays out of your way; no automatic pause described | ✅ physical input pauses immediately (vendor-measured ~5–11 ms on Apple M4) | ❌ |
| Bounded execution | ✅ `max_steps`, per-milestone micro budget, `max_plan_steps`, request timeouts, finite retries | ⚠️ streaming commands with safety gate; explicit step caps not documented | ✅ up to 8 steps per model reply, each validated | ⚠️ policy and progress guards described; exact caps not documented | ❌ you own every loop |
| Screen-content masking (password managers, secret fields) | ❌ frames are sent as captured | ✅ known password manager windows blacked out; typed text kept out of logs (length/kind only) | Not documented | Not documented | ❌ |
| Strict action allowlist | ✅ 6 executable actions plus `done`, schema- and bounds-validated; no shell, no clipboard, no file APIs | ✅ command set with safety gate; no shell tool described | ✅ 14 actions; no shell, no background-app automation | ✅ desktop tools plus policy; no shell tool described | ❌ full OS access; whatever your script does |
| Audit trail | ✅ JSONL trace of every event + offline `replay` command | ✅ local JSONL with six timing clocks, `freefall replay` and `bench` | ⚠️ task history with per-action results | ✅ `events --jsonl`, logs, `bench --json` | ❌ none by default |

## Honest scorecard

### Where sayclick is the right pick

- **You want a Python codebase you can read in an afternoon.** The core is a
  handful of stdlib modules; there is no binary, no Electron shell, no vendor
  SDK. `Backend.complete(request) -> str` is the only thing a new provider must
  implement.
- **You want zero required dependencies and a clean pip install.** The core
  needs nothing outside the standard library; `desktop` and `voice` are opt-in
  extras. It runs the same way from a bare Python 3.10+ install on Windows,
  macOS, or Linux for mock, plan, replay, and doctor.
- **You want dry-run to be the default and the mock to be truly offline.**
  Anything you have not explicitly enabled with `--live` or `dry_run = false`
  (or `SAYCLICK_DRY_RUN=false`) never touches real input, and `--mock` never
  needs a key, network, screen, or microphone.
- **You want a deterministic record.** Every action, reason, pixel target, and
  frame dimension is in one JSONL file, and `sayclick replay` re-validates it
  offline. Traces are a good basis for regression tests and bug reports.
- **You want native Ollama and a split planner/fast-path prompt out of the box.**
  The planner gets one strong model and one screenshot; the fast path gets a
  cheap vision model and a fresh frame every tick, with repair prompts for JSON
  that fails schema validation.
- **You are building on top of the loop.** Embedding `Agent` in a test harness,
  swapping `Backend` for a local model, or adding a driver or action is
  straightforward; the test suite does all of this with fakes.

### Where others are ahead of sayclick

| If you need… | Pick | Because sayclick 0.1.0 lacks it |
| --- | --- | --- |
| A polished app for macOS (or preview Windows/Linux) with streaming voice, background operation, spoken replies, and built-in commands | **freefall** | sayclick is a CLI that drives the real pointer, records fixed-length voice clips, and has no GUI, no spoken replies, and no streamed commands |
| A friendly signed installer that a non-terminal user can set up, including a fully local bundled model | **opensky** | sayclick requires a terminal, a Python install, and separately configured model access |
| A single fast native binary with HUD overlays, MCP server, physical-takeover pause, and native Wayland | **DeskDive** | sayclick needs Python and the `desktop` extra on Linux/macOS, is X11-only, and has no MCP or overlay layer |
| Hard confirmation gates before irreversible actions | **freefall, opensky, or DeskDive** | sayclick has no interactive confirmation dialog; safety rests on dry-run review, prompts, the kill switch, and the step budget |
| Zero model cost, perfect determinism, and no network for a stable UI you already know | **raw pyautogui** | Every sayclick decision is a model call; a script is faster, cheaper, and exact for a fixed workflow |
| Multi-monitor and Retina/background precision | **freefall or DeskDive** | sayclick captures and controls only the primary display |
| Masking passwords and keeping typed secrets out of logs | **freefall** | sayclick traces include typed text and frames are sent unmodified |

### Raw pyautogui scripts in detail

A raw PyAutoGUI script is not a lesser tool; it is a different trade-off. If
your workflow is fixed ("every Friday, open this app, click these coordinates,
paste this report"), a 20-line script beats any LLM agent on speed, cost, and
predictability.

What you write yourself when you skip sayclick:

| Job | sayclick gives you | Raw pyautogui gives you |
| --- | --- | --- |
| Understanding a fuzzy spoken goal | Planner model + validated milestones | Nothing — you hard-code the steps |
| Seeing the screen and finding targets | Screenshot per tick + vision model returning normalized coordinates | Nothing — you hard-code pixel coordinates or write your own CV/OCR matching |
| Turning coordinates into clicks | `resolve_pixel` validation plus driver selection (pyautogui, pynput, or Windows SendInput) | `pyautogui.click(x, y)` at pixel positions you computed |
| Guardrails | Schema validation, bounds checks, step budgets, request retries, JSON repair | Whatever `try/except` and sleeps you add |
| Adapting when the UI shifts | Next screenshot lets the fast path retry or adjust within the milestone budget | Your script crashes or clicks the wrong thing |
| Audit and replay | JSONL trace and `sayclick replay` | Nothing |
| Cost | Per-run model tokens (free with local Ollama or mock) | Free |

Interestingly, the two are not exclusive: sayclick's live executor prefers
`pyautogui` as its driver when the `desktop` extra is installed, so you can use
sayclick as the reasoning layer and still rely on PyAutoGUI underneath. For
fixed, high-frequency tasks, keep the script; for tasks that need reading the
screen and deciding what to click, that is the part sayclick adds.

## Choosing in ten seconds

- **"I want the most capable voice desktop app for my Mac and I do not want to
  touch Python."** → freefall.
- **"I am not a developer and I want a setup wizard with a local model
  option."** → opensky.
- **"I want a tiny native binary, Wayland, MCP, and overlays for my coding
  agents."** → DeskDive.
- **"My task never changes and I know the exact clicks."** → a pyautogui
  script (or any deterministic automation tool).
- **"I want a transparent, installable Python agent with any model, offline
  mock, dry-run by default, and replayable JSONL traces that I can read, extend,
  and embed."** → sayclick.

## Sources

Compiled 25 December 2026 from:

- freefall: <https://github.com/walidboulanouar/freefall>,
  <https://freefall.run/>
- opensky: <https://github.com/saadkamal/opensky>,
  <https://saadkamal.github.io/opensky/>,
  <https://github.com/saadkamal/opensky/blob/main/PRODUCT.md>
- DeskDive: <https://github.com/lymvista/DeskDive>,
  <https://lymvista.github.io/DeskDive/llms-full.txt>
- PyAutoGUI: <https://github.com/asweigart/pyautogui>
- sayclick: this repository, version 0.1.0 (source, tests, and
  [SECURITY.md](../SECURITY.md))

All third-party names and trademarks belong to their respective authors. If a
competitor row here is out of date or unfair, open an issue with a source and
we will correct it.
