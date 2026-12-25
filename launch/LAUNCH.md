# sayclick launch kit

Draft copy for launch day. Replace `[REPO_URL]` with the public repository URL and
`[DEMO_GIF]` with the recorded demo (the GIF should show the offline mock quickstart, or a
clearly labeled dry-run — never fake a live click). Keep the tone honest: sayclick is an
alpha, the mock demo is a simulation, and prompts are not a security boundary.

Quick pre-flight:

- [ ] `pytest -q` passes; `sayclick run "Open the demo folder and verify the three files" --mock` works on a clean clone.
- [ ] `examples/mock-trace.jsonl` replays cleanly.
- [ ] `README.md` placeholder links (`<your-fork-url>`, `docs/demo.gif`) are replaced and the `fleetdeck` / `pocketagent` links point to the published sibling repos.
- [ ] Upload `assets/social-preview.svg` (or a PNG export) as the GitHub social preview; confirm `assets/banner.svg` renders in the README.
- [ ] Demo GIF is under ~8 MB and readable at 720–800 px wide.
- [ ] You can answer "how is this different from a full framework?" in two sentences: smaller surface, any backend, zero required dependencies, dry-run-first, explicit repair + replay.
- [ ] No vote requests anywhere. Let the work earn attention.

---

## Show HN

**Title (68 chars):**

```text
Show HN: Sayclick – voice and screen computer-use agent with any model
```

**Body:**

```text
Hi HN — I built sayclick, an open-source (MIT) voice + screen computer-use agent. It takes a typed or spoken goal, looks at your screen, and executes one validated micro-action at a time: move, click, scroll, wait, type, or key.

The model loop has two tiers on purpose:
- A planner model gets the goal (and initial screenshot) and returns a bounded JSON plan of milestones.
- A cheap, vision-capable fast-path model gets a fresh downscaled screenshot every tick and picks exactly one action, with a mandatory reason and a step_complete flag. Once the plan is exhausted it does a final verification call and either returns done or one corrective action.

It works with OpenAI-compatible endpoints, Anthropic, native Ollama, or a deterministic mock backend. The runtime is stdlib-first (zero required dependencies). On Windows, screen capture (GDI), live input (SendInput), microphone detection (winmm), and the Esc kill switch polling all work through ctypes without extras. Optional extras add Pillow/pyautogui/pynput, and local voice input via sounddevice + faster-whisper.

The safety choices are the part I'd most like feedback on:
- Dry-run is the default build; --live is an explicit opt-in.
- The mock backend is ALWAYS dry-run: synthetic 960x540 frame, no API key, no network, no display, no real input. It simulates a 3-step task so CI and first-run demos need zero setup.
- Coordinates from models are normalized [0, 1], schema-validated, and resolved against the full-resolution screen before being checked against frame bounds. Invalid actions trigger a repair prompt with the exact error, then a clean failure and trace after bounded retries.
- The Executor polls the configured kill switch (Esc by default) before every action and during waits. max_steps plus a per-milestone cap stop runaway loops.
- Every run writes JSONL with decisions, reasons, coordinates, and outcomes (no screenshots or keys). `sayclick replay` deterministically re-validates recorded actions as a dry-run without executing anything.

Why now: the December 2026 freefall/opensky wave has made two-tier vision loops cheap enough for a solo developer, and voice + screen agents are the fastest-growing repo category on GitHub. Most tools in the space are tied to one vendor, need a cloud key before you see anything, or click first and log later. I wanted the small, hackable, any-model, dry-run-first version.

Try the full loop in 30 seconds with no API key and no display:

  git clone [REPO_URL]
  cd sayclick
  python -m pip install -e .
  sayclick run "Open the demo folder and verify the three files" --mock
  sayclick replay examples/mock-trace.jsonl

Other commands: `sayclick doctor` checks env, model config, screen, audio, input driver, and optional voice extras; `sayclick plan "goal"` is text-only; `sayclick voice` records a short clip and transcribes it locally before running.

Honest limits: this is an alpha. Capture is primary-display only and multi-monitor/DPI behavior is not fully solved; native Wayland capture isn't there yet; macOS needs Screen Recording/Accessibility permissions. LLM agents can misclick, and prompt instructions are not a security boundary — don't run live mode on irreversible tasks without a sandbox. Voice input is a fixed-length local recording, not a wake-word assistant.

Feedback I'm looking for: the planner/fast-path split, the JSON repair loop, the safety defaults, which backend to add next, and war stories from anyone running vision models against real desktops. Repo, demo GIF, and roadmap are linked below. Thanks for reading.

[REPO_URL]
[DEMO_GIF]
```

---

## X / Twitter thread

Seven posts, each under 280 characters. Attach `[DEMO_GIF]` to post 1 and link the repo in post 7.

**1/7**

```text
Say it. It clicks.

I built sayclick: an open-source voice + screen computer-use agent that works with any model — OpenAI-compatible, Anthropic, local Ollama, or an offline mock. No API key, display, or extra deps needed to try it.

[DEMO_GIF]
```

**2/7**

```text
Two model tiers:
• Planner: goal -> bounded JSON plan
• Cheap vision fast-path: fresh downscaled screenshot -> ONE action (move/click/scroll/wait/type/key/done)

Every decision needs a reason + step_complete flag. Final call: done or one corrective action.
```

**3/7**

```text
Models return messy JSON. sayclick pulls the object out, validates the schema + normalized [0,1] coords, then sends an exact repair prompt with the error.

Still broken after the retry budget? Clean error + trace. No half-executed click.
```

**4/7**

```text
Safety is the default, not a flag:

• dry-run is the default; --live is opt-in
• mock is ALWAYS dry-run (synthetic frame, 3 simulated steps)
• Esc kill switch before actions + during waits
• step budgets + per-milestone cap
• JSONL traces + deterministic replay
```

**5/7**

```text
Stdlib-first: zero required dependencies.

On Windows, GDI capture, SendInput, winmm audio checks + Esc polling run on pure ctypes. Extras add Pillow/pyautogui/pynput, and local voice via sounddevice + faster-whisper: speak, see the transcript, run the plan.
```

**6/7**

```text
Try the full loop in 30 seconds with no key and no display:

git clone [REPO_URL]
cd sayclick
python -m pip install -e .
sayclick run "Open the demo folder and verify the three files" --mock
sayclick replay examples/mock-trace.jsonl
```

**7/7**

```text
Built for the Dec 2026 freefall/opensky wave: cheap vision tokens + open routing make voice + screen agents practical for solo devs.

MIT licensed. Feedback, backends and benchmarks welcome. Star it if useful; meet siblings fleetdeck + pocketagent.

[REPO_URL]
```

Character count note: verify each post after inserting the real URL/GIF; if any exceed 280, trim the last line or move the link to a reply.

---

## Reddit — r/LocalLLaMA

**Title:**

```text
sayclick – a local-first voice + screen computer-use agent for Ollama, dry-run by default
```

**Body:**

```text
Hi r/LocalLLaMA, I built sayclick and wanted to share it here because the local path is the one I actually care about.

What it is: an MIT-licensed voice + screen computer-use agent. You give it a goal (typed or spoken), it plans with a planner VLM, then a smaller vision fast-path model looks at a downscaled screenshot each tick and chooses one action: move, click, scroll, wait, type, key, or done. Every action is schema-checked, coordinate-checked, and recorded in a JSONL trace.

Local-first details:
- Native Ollama backend (`/api/chat`, `stream: false`, JSON format), default config uses qwen2.5vl:7b as planner and qwen2.5vl:3b as fast-path — swap in whatever vision models fit your VRAM. Frames stay on your machine when you use Ollama.
- Optional voice input runs faster-whisper locally on CPU (`pip install -e ".[voice]"`), no speech cloud. Fixed-length recording (`--seconds`), then the transcript becomes the goal.
- Runtime is stdlib-first; capture/input extras (Pillow, pyautogui, pynput) are optional on Windows, recommended for live use elsewhere.

Try it with zero downloads, no key, no display, no GPU:
  git clone [REPO_URL] && cd sayclick
  python -m pip install -e .
  sayclick run "Open the demo folder and verify the three files" --mock
  sayclick replay examples/mock-trace.jsonl
The mock backend is a deterministic 3-step simulation against a synthetic 960x540 frame and is always forced to dry-run. It never captures your real screen or touches input. With a real backend, `--dry-run` still calls the model on a downscaled screenshot but never moves your mouse; `--live` is an explicit opt-in.

Safety defaults since this is controlling a desktop: dry-run by default, Esc kill switch before every action and during waits, max-step + per-milestone budgets, mandatory `reason` per decision, repair prompts for bad JSON/model slop, clean errors instead of tracebacks, and deterministic trace replay that re-validates without executing.

Honest limitations: alpha; primary display only for now; multi-monitor/DPI and native Wayland capture are open work; local 3B–7B VLMs will sometimes misread small UI elements; prompts are not a security boundary, so don't run live on irreversible tasks without a sandbox/VM.

What I'd love from this community:
1. Which Ollama vision models/prompt tweaks actually hold up for small UI targets on 8–24 GB VRAM?
2. Is a 7B planner + 3B fast-path the right split, or would you run one model for both?
3. War stories about JSON schema reliability or grounding coordinates with local VLMs.

Config example for Ollama is in examples/sayclick.toml; repo here: [REPO_URL]. I'm the author; happy to answer questions and take model-recommendation PRs.
```

---

## Reddit — r/programming

**Title:**

```text
sayclick: a dry-run-first computer-use agent with a two-tier model loop and zero required dependencies
```

**Body:**

```text
I built sayclick, an open-source (MIT) voice + screen computer-use agent in Python 3.10+. Sharing the engineering side because r/programming tends to care more about the internals than the demo.

Architecture:
- Planner model receives the goal + initial frame and returns a bounded JSON plan of milestones.
- Fast-path model receives a fresh downscaled frame each tick and returns ONE action (move/click/scroll/wait/type/key/done) with a mandatory reason and step_complete flag. After the plan, a final verification call returns done or one corrective action.
- Structured output is handled outside transports. JSON is extracted with a string-aware balanced-brace scanner (handles prose/fences); schema failures trigger a repair prompt containing the error, bad output, and schema hint, up to a retry budget, then a clean ModelFormatError.

Things that were more interesting than expected:
- Coordinates: models emit normalized [0,1] values. Frames are downscaled to <=1280 wide for vision cost, but actions resolve against the full-resolution display dimensions so live clicks don't drift when downscaled. Replay runs the same parser + pixel math.
- Stdlib-first on Windows: Pillow if installed for JPEG capture, otherwise GDI BitBlt + GetDIBits → RGB → nearest-neighbor downscale → PNG via zlib. Live input prefers pyautogui then pynput, else ctypes SendInput with absolute mouse coords, wheel events, and UTF-16 Unicode typing. Esc kill switch can be a pynput listener or GetAsyncKeyState polling.
- Kill switch + budgets: polled before every action and inside waits (which sleep in small slices); max_steps and per-milestone micro-action caps make runaway loops a recorded status ("budget_exhausted"/"stalled").
- Traces: one JSON object per line (run_start, frame, plan, decision, action, model_repair, warning, error, finish). `sayclick replay` re-validates actions and frame bounds, prints intended pixel targets as a dry-run, skips killed actions, and reports line-numbered errors. It never calls models or input.
- HTTP layer: urllib with retries for 408/409/425/429/5xx and transport errors with exponential backoff, no retry on 401/403, key redaction, clean envelopes for OpenAI-compatible, Anthropic Messages, and native Ollama.
- Python 3.10: fallback TOML subset parser when tomllib/tomli are absent (tested against tomllib output). Stdlib only at runtime; optional extras for Pillow/pyautogui/pynput, sounddevice/faster-whisper, pytest.

The safety posture is deliberate: dry-run is the default config; the offline mock backend is always forced to dry-run (synthetic frame, 3-step simulation); nothing live happens without --live or dry_run = false.

Tests: pytest suite with scripted model backends, fake drivers, fake clock/kill switch, a localhost ThreadingHTTPServer for backend request/error/retry tests, and injected voice recorder/transcriber. No API keys, display, microphone, or real input APIs in tests.

Try the no-key, no-display loop:
  git clone [REPO_URL] && cd sayclick
  python -m pip install -e .
  sayclick run "Open the demo folder and verify the three files" --mock
  sayclick replay examples/mock-trace.jsonl

Known rough edges: alpha, primary-monitor only, DPI/multi-monitor not battle-tested, no native Wayland capture, pyautogui typing is ASCII-limited (pynput and Windows SendInput handle Unicode), and local VLMs still misread tiny UI targets. I'm the author; critique of the loop design, error handling, and Windows/SendInput code especially welcome. Repo: [REPO_URL]
```

---

## Five alternative title hooks

Use these if the primary titles underperform or need a different angle per channel.

1. **Show HN:** `Show HN: Sayclick – the dry-run-first computer-use agent for any model`
2. **Show HN / X:** `Show HN: Say a goal, watch it plan, and don't let it click until you say go`
3. **X / Reddit:** `A voice + screen agent that runs a 3-step demo with no API key and no display`
4. **Reddit / blog:** `Say it. It clicks. Computer-use with a planner, a cheap fast model, and a kill switch`
5. **Reddit / HN:** `Any model, Esc to stop: a small open-source voice + screen agent`

---

## Reply kit (keep handy during launch)

- **"Is the 3-step demo real?"** It's a deterministic simulation: mock backend, synthetic frame, forced dry-run, same loop/validation/trace code as real backends. A live run needs a real vision model and `--live`.
- **"Why not just one model?"** Cost and latency: planning benefits from a stronger model; per-tick grounding can use a cheap vision model. Both are configurable per backend, so one model works too.
- **"How do you stop it?"** `Esc` (or the configured key) is polled before every action and during waits; Ctrl+C also works; `max_steps` and `micro_steps_per_plan_step` bound the loop; live mode is opt-in.
- **"Does it send my screen to the cloud?"** With mock, never. With Ollama, stays local. With hosted OpenAI/Anthropic, the downscaled frame is sent to your configured endpoint. Traces exclude images and keys, but include goals/typed text.
- **"What about Wayland / multi-monitor / macOS?"** Not solved yet: primary display only, Pillow capture on Linux needs X11/XWayland, macOS needs Screen Recording/Accessibility grants. Roadmap and PRs welcome.
- **"Where are fleetdeck and pocketagent?"** Related sibling projects from the same crew; links are in the README.
