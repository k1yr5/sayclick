# sayclick FAQ

Short, direct answers to the twelve questions people ask before letting a voice
agent touch their desktop. Everything below describes sayclick 0.1.0 as shipped;
where a limitation exists, it is named instead of hidden.

## 1. What actually leaves my computer when sayclick runs?

It depends on the backend you choose, and nothing else phones home.

- **Screen frames.** Before planning and before every micro-action, sayclick
  captures the primary display, downscales it so it is at most 1280 pixels wide
  (`max_width = 1280`), and encodes it as JPEG at quality 70 (Pillow) or PNG
  (the stdlib Windows capture path). That frame is sent to your configured model
  backend. With a cloud backend it goes to that provider; with Ollama on
  `127.0.0.1` it never leaves the machine.
- **Text.** Your goal, the plan, the current milestone, and the previous action
  result are sent to the model on the same request. The `reason` field the model
  returns is stored in the trace.
- **Voice.** If you use `sayclick voice`, the clip is transcribed locally with
  `faster-whisper` on the CPU. Audio is not uploaded to a speech API; only the
  transcript becomes the goal.
- **Keys.** API keys are read from environment variables only, sent only in
  request headers, never written to traces, and never included in error output.
  sayclick does not parse `.env` files itself; load one in your shell or process
  manager if you want that workflow.
- **Traces.** Written locally to `traces/run-*.jsonl`. They contain the goal,
  the plan, every action (including text you asked it to type), and frame
  metadata such as size and byte count, but not the image bytes. Treat traces as
  sensitive and redact them before sharing.

There is no telemetry, no account, and no update check. If Ollama is running on
another machine rather than localhost, then of course frames travel to that
machine.

## 2. Can I run it fully locally, with no cloud at all?

Yes, in two ways.

1. **Local vision model with Ollama.** Install Ollama, pull a vision model, and
   run against your own server:

   ```bash
   ollama pull qwen2.5vl:7b
   ollama pull qwen2.5vl:3b
   sayclick run "Your goal here" --backend ollama
   ```

   sayclick talks to Ollama's native `/api/chat` endpoint on
   `http://127.0.0.1:11434`, sends frames as base64 `images`, and requests JSON
   output. Speech-to-text, when you use the voice extra, is also local.
2. **The offline mock backend.** `sayclick run "..." --mock` needs no key,
   network, model, or microphone. It runs a deterministic three-step simulated
   task as a dry-run against a synthetic frame.

You can also point the OpenAI-compatible backend at any loopback server (LM
Studio, vLLM, llama.cpp server, LiteLLM on localhost). Loopback base URLs need
no API key.

## 3. Is dry-run really safe? What does it and does not do?

Dry-run is the default. A run only sends real mouse and keyboard input when you
pass `--live` (or set `dry_run = false` in config) against a non-mock backend.

In dry-run, sayclick still captures and sends the screen, asks the model for a
plan and for each micro-action, validates every action's JSON schema, converts
normalized coordinates to pixels against the full-resolution display size, and records the
exact action it *would* take, such as
`[DRY-RUN] would click left at (0.42, 0.36) -> pixel (403, 194)`. It never
imports or initializes a live input driver and never moves the pointer or sends
keystrokes.

Two caveats worth knowing:

- Dry-run is a plan review, not a sandbox for your screen contents. It still
  captures your real display and sends the frame to your backend unless you use
  `--mock`. On a headless machine, dry-run falls back to a synthetic frame and
  logs a warning.
- The model never sees the result of its own actions in dry-run, so the plan can
  drift where a live run would have corrected itself from the new frame. Read it
  as "what the agent intends", then run live while watching.

The mock backend is always dry-run, even if you pass `--live`.

## 4. What does a run cost in API calls?

Count requests, not minutes. One run makes:

- **1 planner call** with the initial screenshot, asking for a plan of up to 8
  milestones.
- **1 fast-path call per micro-action**, each with a fresh downscaled
  screenshot, plus one final verification call that returns `done`.

A typical 4-step task takes 5 to 12 fast-path calls, so roughly 6 to 13 vision
requests in total. The default `--max-steps` budget is 12 executed actions
(rising to 200 if you raise it), and `micro_steps_per_plan_step = 3` stops the
run if one milestone has not completed within three actions.

Each request carries one image capped at 1280 pixels wide, typically 60 to 250
KB as JPEG depending on screen content, plus a few hundred tokens of prompt
text. The exact price depends on your provider's current per-token rates; on
"mini" or "nano" class models a short task is normally cents, not dollars, but
check your provider's pricing page rather than trusting a blog number. To keep
costs down, use a stronger model as planner, a cheap fast vision model for the
fast path, and a dedicated key with a spend cap. `--dry-run` makes the same
calls, so budget for it the same way.

## 5. How fast is it?

Latency is dominated by the model backend, not by sayclick.

- **Local work per tick** (capture, downscale, encode, validate JSON, resolve
  coordinates) is milliseconds. The stdlib HTTP client adds no overhead of its
  own.
- **Each tick waits on a network round trip to a vision model.** A cloud
  fast-path call is typically around a second; a local 3B vision model depends
  heavily on your GPU and can take several seconds per call.
- **Live mode is rate-limited to `fps`**, default `2.0`, so at most two
  ticks per second; after each non-wait action the executor also pauses
  `settle_ms = 250` for the UI to catch up. Dry-run and mock skip the rate limit.
- **The planner runs once**, so plan generation is a single request on top of
  the per-action loop. `request_timeout_s` defaults to 30 seconds, with up to 2
  retries on timeouts, 429s, and 5xx responses.

So a short cloud-backed task with five actions usually lands in the 8 to 20
second range; local models are slower but keep everything on the machine.
Network-heavy pages and `wait` actions add to that. We publish no benchmark
numbers we have not measured ourselves, so treat any single figure as anecdotal.

## 6. Which models can I use?

Any vision-capable model that your chosen backend can serve, because every
fast-path decision and every `run` planner call includes a screenshot. The
built-in defaults per backend are:

| Backend | Planner default | Fast-path default |
| --- | --- | --- |
| `openai` | `gpt-4.1-mini` | `gpt-4.1-nano` |
| `anthropic` | `claude-sonnet-4-5` | `claude-haiku-4-5` |
| `ollama` | `qwen2.5vl:7b` | `qwen2.5vl:3b` |
| `mock` | `mock-planner` | `mock-fast` |

Override either model with `SAYCLICK_PLANNER_MODEL` / `SAYCLICK_FAST_MODEL`, or
`[model] planner` and `fast` in `sayclick.toml`. The `openai` backend speaks the
OpenAI chat-completions format, so any OpenAI-compatible provider — OpenAI,
OpenRouter, LM Studio, vLLM, llama.cpp server, or a hosted provider with
vision-capable models — works by changing the base URL and model names. Hosted
model catalogs change quickly; check [BACKENDS.md](BACKENDS.md) and your
provider's console for current vision models.

A text-only model cannot drive `run`, because the frame is attached to the
request. It can still answer `sayclick plan "..."`, which sends no image. If a
model ignores instructions and returns prose instead of JSON, sayclick makes up
to two text-only repair attempts before failing with a clean error. See
[BACKENDS.md](BACKENDS.md) for recipes and model pairings.

## 7. Does it work on Linux and macOS, or only Windows 11?

The core is pure Python standard library and runs on Windows, macOS, and Linux
with Python 3.10 or newer. What differs is how much works without extras:

- **Windows 11** is the primary, most-tested path. Screen capture needs no
  third-party package (GDI via `ctypes`), and live input needs no package either
  (`SendInput` via `ctypes`). The optional `desktop` extra (Pillow, pyautogui,
  pynput) improves capture quality and adds the cross-platform kill-switch
  listener.
- **macOS** works with the `desktop` extra: Pillow for capture, pyautogui or
  pynput for input, pynput for the kill switch. You must grant Screen Recording,
  Accessibility, and Microphone permissions to the terminal or Python app that
  runs sayclick.
- **Linux** works with the `desktop` extra on an X11 session: Pillow capture,
  pyautogui or pynput input, pynput kill switch. Wayland is not supported for
  live control in 0.1.0, and there is no stdlib capture path on either platform.

In every environment, `--mock` and `sayclick replay` work offline, and
`sayclick doctor` tells you which capture path, input drivers, audio devices,
and voice extras it found.

## 8. What permissions does it need?

- **Windows.** None beyond a normal user account. sayclick does not request
  elevation and does not bypass UAC. Because Windows blocks lower-integrity
  processes from sending input to elevated windows, it cannot click inside an
  app running as administrator unless you launch sayclick elevated yourself,
  which is not recommended. For live runs, allow microphone access only if you
  use `sayclick voice` (Settings, Privacy and security, Microphone).
- **macOS.** Grant Screen Recording (for capture), Accessibility (for synthetic
  mouse and keyboard input), and Microphone (only for `voice`) to the terminal
  or Python binary you launch. Input Monitoring may also be requested for the
  pynput kill-switch listener.
- **Linux.** Run inside an X11 session with access to your `DISPLAY`. The
  `voice` extra needs PortAudio (`libportaudio2` on Debian and Ubuntu) and an
  ALSA or PulseAudio input device. `sayclick doctor` reports what it detects.

sayclick never asks for your passwords, never reads keychain or credential
stores, does not install a service or daemon, and does not open network ports.

## 9. How do I stop it if it goes wrong?

Three ways, in order of bluntness:

1. **Kill switch: `Esc` by default.** In live mode the agent starts a kill
   switch. If `pynput` is installed it uses a global keyboard listener; on
   Windows without extras it polls `GetAsyncKeyState` through `ctypes`. The
   switch is checked before every decision, before every action, and repeatedly
   during `wait` actions. When it fires, the run stops immediately, the trace is
   closed with status `killed`, and the CLI exits with code 3.
2. **Ctrl+C.** Always works, even when no listener is available. The trace gets
   a `finish` event with status `killed` and the CLI exits with code 130.
3. **Take over the mouse and keyboard.** This is not an automatic pause in
   0.1.0, unlike some GUI agents, but anything you do manually takes effect
   immediately; press `Esc` or `Ctrl+C` first so the agent does not fight you.

Change the key in `sayclick.toml` with `[hotkeys] kill_switch = "f8"` or
`SAYCLICK_KILL_SWITCH=f8`. Supported keys are `esc`, `f1` through `f12`,
`pause`, `scroll_lock`, `insert`, `home`, `end`, `page_up`, and `page_down`,
plus aliases such as `escape`, `pgup`, and `pgdn`. The kill switch is not armed
in dry-run or mock mode because nothing is being controlled.

## 10. Does it support multiple monitors?

Not yet. sayclick 0.1.0 captures and controls the primary display only:

- The Windows GDI capture path asks for `GetSystemMetrics(0)` and
  `GetSystemMetrics(1)`, which are the primary monitor's dimensions.
- The Pillow path calls `ImageGrab.grab()` with its default settings, which also
  captures the primary display. Input coordinates are resolved against the
  full-resolution dimensions of that primary display, so clicks land on the
  primary monitor.

If the window you care about is on a secondary display, the model cannot see it
and actions will not reach it. Workarounds that work today: move the task window
to the primary display, or temporarily make that display the primary one in your
OS display settings. Virtual desktops other than the active one are likewise
invisible. Multi-monitor capture and coordinate mapping are natural next steps;
until they ship, `sayclick doctor` reports the pixel size of the display it will
capture so you can confirm what the agent sees.

## 11. What about DPI scaling and mixed display scaling?

This is the area where normalized coordinates pay off. Models never output
pixels: they return `x` and `y` in `[0.0, 1.0]` relative to the screenshot they
were shown. Right before execution, sayclick converts those values using the
full-resolution display dimensions (`floor(x * (width - 1) + 0.5)`) and
validates that the result is inside those bounds. The captured frame and the
input injection are both aimed at the same primary display, so the mapping
stays proportional whether the screen is reported at 1920 x 1080 physical pixels
or at 1280 x 720 logical pixels under 150% scaling.

In practice: single-display setups at any scaling factor work without
adjustment, and screenshots are downscaled to `max_width` (1280 by default)
before they are sent, so a 4K display does not multiply image cost by four.
Normalized `(0.5, 0.5)` resolves to pixel `(960, 540)` on a 1920 x 1080 display
even though the model saw a 1280 x 720 frame.

Known edges: mixed-DPI multi-monitor layouts are out of scope until
multi-monitor capture exists, and on fractional scaling some GPU control panels
report sizes that differ from what Pillow grabs. If clicks look consistently
offset on your machine, run `sayclick doctor` (it prints
`original -> captured` dimensions and the capture path) and attach that line and
a dry-run trace to an issue so the mapping can be checked against your exact
setup.

## 12. Can it run offline?

Yes, for the two modes that do not call a remote model:

- **`--mock` is fully offline.** It generates a synthetic 960 x 540 frame in
  memory, plans a fixed three-step task (hover, click, scroll), validates each
  action, and writes a trace. No network, no API key, no screen capture, no
  microphone, no input driver. It is the right way to try the CLI, write tests,
  or record a demo on a plane.
- **Local Ollama or a local OpenAI-compatible server is offline** once the
  model weights are downloaded. Frames and goals stay on the machine or LAN.
- **`sayclick replay traces/<file>.jsonl` is offline.** It re-validates every
  recorded action against its frame bounds and prints what would have happened,
  without executing anything.

Two things do need connectivity the first time: cloud backends, obviously, and
the optional voice extra, because `faster-whisper` downloads its Whisper model
weights (the `base` model by default) on first use. After that, transcription
runs on the CPU with no network. The core package has zero required
dependencies, so `pip install sayclick` followed by a `--mock` run works
without pulling anything else from the network.
