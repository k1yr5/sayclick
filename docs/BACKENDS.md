# sayclick backends and model setup

sayclick has zero required runtime dependencies and talks to every model over
plain HTTP using the Python standard library. You pick a backend, optionally
pick two different models for it (a planner and a fast-path model), and sayclick
does the rest.

Everything on this page applies to **sayclick 0.1.0**. Model names change faster
than software does; when a provider's console disagrees with this page, trust
the console and override the model names as shown below.

## Contents

- [How a backend is chosen](#how-a-backend-is-chosen)
- [Environment variable reference](#environment-variable-reference)
- [sayclick.toml reference](#sayclicktoml-reference)
- [Setting environment variables on each OS](#setting-environment-variables-on-each-os)
- [Recipe: mock (offline, no key)](#recipe-mock-offline-no-key)
- [Recipe: Ollama local](#recipe-ollama-local)
- [Recipe: OpenAI-compatible endpoints](#recipe-openai-compatible-endpoints)
- [Recipe: Anthropic](#recipe-anthropic)
- [Choosing planner and fast-path models](#choosing-planner-and-fast-path-models)
- [Troubleshooting](#troubleshooting)

## How a backend is chosen

Precedence, lowest to highest:

1. Built-in defaults (backend `mock`, dry-run on).
2. `sayclick.toml` — from `--config PATH`, else `$SAYCLICK_CONFIG`, else
   `./sayclick.toml` in the current directory.
3. Environment variables (`SAYCLICK_*` and provider key variables).
4. Command-line flags: `--mock`, `--backend`, `--dry-run`, `--live`,
   `--max-steps`, `--config`.

The four backends are `openai`, `anthropic`, `ollama`, and `mock`. `--mock` is a
shorthand that forces `mock` and conflicts with `--backend`; `--backend openai`
selects the OpenAI-compatible client.

| Backend | Wire protocol | Default base URL | Endpoint used | Key required? |
| --- | --- | --- | --- | --- |
| `openai` | OpenAI Chat Completions | `https://api.openai.com/v1` | `{base}/chat/completions` | Yes, unless the base URL is loopback |
| `anthropic` | Anthropic Messages | `https://api.anthropic.com` | `{base}/v1/messages` | Yes (any non-empty value for a proxy) |
| `ollama` | Ollama native chat | `http://127.0.0.1:11434` | `{base}/api/chat` | No (optional bearer token) |
| `mock` | None — deterministic simulator | — | — | No |

API keys are read from the environment only. They are sent in request headers
and are never written to traces or printed in errors.

## Environment variable reference

### Selecting the backend and models

| Variable | Default | What it does |
| --- | --- | --- |
| `SAYCLICK_BACKEND` | `mock` | `openai`, `anthropic`, `ollama`, or `mock` |
| `SAYCLICK_PLANNER_MODEL` | per backend | Model used for the one-shot plan |
| `SAYCLICK_FAST_MODEL` | per backend | Model used for every micro-action |
| `SAYCLICK_BASE_URL` | per backend | Overrides the base URL for the active backend |
| `SAYCLICK_API_BASE_URL` | — | Alias for `SAYCLICK_BASE_URL` (applied after it, so it wins) |
| `SAYCLICK_OPENAI_BASE_URL` | `https://api.openai.com/v1` | Base URL used only when backend is `openai` |
| `SAYCLICK_ANTHROPIC_BASE_URL` | `https://api.anthropic.com` | Base URL used only when backend is `anthropic` |
| `SAYCLICK_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Base URL used only when backend is `ollama` |
| `SAYCLICK_CONFIG` | — | Path to a TOML config file |

Base URLs must be `http://` or `https://` and trailing slashes are stripped. For
OpenAI-compatible providers, do not append `/chat/completions`; give the root
that precedes it (for example `https://api.openai.com/v1`), and the adapter adds
the path. For Anthropic, sayclick appends `/v1/messages` unless the base URL
already ends in `/v1` or `/v1/messages`. Ollama's native base URL is the server
root (`http://127.0.0.1:11434`); the adapter adds `/api/chat`.

### Credentials

| Variable | Used by | Notes |
| --- | --- | --- |
| `OPENAI_API_KEY` | `openai` | Checked before `SAYCLICK_API_KEY` |
| `ANTHROPIC_API_KEY` | `anthropic` | Checked before `SAYCLICK_API_KEY` |
| `OLLAMA_API_KEY` | `ollama` | Optional; sent as `Authorization: Bearer` if set |
| `SAYCLICK_API_KEY` | any backend | Shared fallback; use it for third-party OpenAI-compatible providers |

If you point `openai` at a loopback address (`localhost`, `127.x.x.x`, `::1`),
no key is required and none is sent. The `anthropic` adapter always needs a
non-empty key value; when talking to a local proxy that ignores auth, set
`ANTHROPIC_API_KEY` to any placeholder string the proxy accepts.

### Execution and agent behavior

| Variable | Default | Allowed range | What it does |
| --- | --- | --- | --- |
| `SAYCLICK_DRY_RUN` | `true` | boolean | `false` enables live input control (same as `--live`) |
| `SAYCLICK_MAX_STEPS` | `12` | 1–200 | Action budget per run |
| `SAYCLICK_MAX_PLAN_STEPS` | `8` | 1–30 | Maximum milestones the planner may return |
| `SAYCLICK_MICRO_STEPS_PER_PLAN_STEP` | `3` | 1–10 | Actions allowed per milestone before the run is marked `stalled` |
| `SAYCLICK_FPS` | `2.0` | 0.1–30 | Maximum ticks per second in live mode |
| `SAYCLICK_SETTLE_MS` | `250` | 0–10000 | Pause after each live action |
| `SAYCLICK_REQUEST_TIMEOUT_S` | `30` | 1–300 | Per-request HTTP timeout |
| `SAYCLICK_MAX_RETRIES` | `2` | 0–5 | Transport/5xx retries and JSON repair attempts |
| `SAYCLICK_KILL_SWITCH` | `esc` | key name | Kill-switch key: `esc`, `f1`–`f12`, `pause`, `scroll_lock`, `insert`, `home`, `end`, `page_up`, `page_down`, plus `escape`, `pgup`, `pgdn` aliases |
| `SAYCLICK_TRACE_DIR` | `traces` | any path | Directory for JSONL traces |
| `SAYCLICK_MAX_WIDTH` | `1280` | 160–7680 | Frames are downscaled to at most this width |
| `SAYCLICK_JPEG_QUALITY` | `70` | 1–95 | JPEG quality for Pillow captures |
| `SAYCLICK_CONFIG` | — | path | Config file location |

Booleans accept `1`, `true`, `yes`, `on` and `0`, `false`, `no`, `off`
(case-insensitive). Invalid values fail fast with a one-line error.

## sayclick.toml reference

Drop a `sayclick.toml` in the directory where you run sayclick, or point
`--config` / `SAYCLICK_CONFIG` at one. Every key is optional; unknown sections
or keys are rejected so typos do not silently do nothing.

```toml
[model]
backend = "ollama"
planner = "qwen2.5vl:7b"
fast = "qwen2.5vl:3b"
ollama_base_url = "http://127.0.0.1:11434"

[hotkeys]
kill_switch = "esc"

[capture]
fps = 2.0
max_width = 1280
jpeg_quality = 70

[agent]
dry_run = true
max_steps = 12
max_plan_steps = 8
micro_steps_per_plan_step = 3
settle_ms = 250
trace_dir = "traces"
request_timeout_s = 30
max_retries = 2
```

`[model]` also accepts `base_url`, `openai_base_url`, and
`anthropic_base_url`. A `[model] base_url` wins over the backend-specific URL
keys. Keep API keys out of this file; put them in environment variables.

## Setting environment variables on each OS

sayclick reads variables from the process environment. It does not parse `.env`
files by itself, so export variables in your shell or let your process manager
load them.

**Windows 11 (PowerShell)**

```powershell
# Current terminal only
$env:SAYCLICK_BACKEND = "ollama"

# Persist for future terminals (open a new terminal afterward)
setx SAYCLICK_BACKEND "ollama"
```

**macOS (zsh, the default shell)**

```bash
# Current terminal only
export SAYCLICK_BACKEND=ollama

# Persist
echo 'export SAYCLICK_BACKEND=ollama' >> ~/.zshrc
```

**Linux (bash)**

```bash
# Current terminal only
export SAYCLICK_BACKEND=ollama

# Persist
echo 'export SAYCLICK_BACKEND=ollama' >> ~/.bashrc
```

On macOS and Linux, quoting keys with `export SAYCLICK_API_KEY='...'` keeps
special characters intact and, with a leading space, keeps the line out of
shell history if your shell is configured for that.

## Recipe: mock (offline, no key)

The mock backend is a deterministic simulator. It builds a synthetic 960 x 540
frame in memory, returns a fixed three-step plan (hover, click, scroll), and
produces valid JSON for every decision. It is always dry-run: even with
`--live`, nothing touches your screen or input devices.

```bash
sayclick run "Open the demo folder and verify the results" --mock
sayclick plan "Tidy the Desktop" --mock
```

Use it to verify your install, try the CLI, record a demo without exposing your
desktop, or develop against a stable backend. No configuration is needed, and
it works on any OS with Python 3.10+.

## Recipe: Ollama local

Keep screenshots, goals, and transcripts on your own machine. The `ollama`
backend uses Ollama's native `/api/chat` endpoint, sends each frame in the
message's `images` array, sets `stream: false`, requests JSON output with
`format: "json"`, and sets `temperature: 0`.

### 1. Install Ollama

- **Windows 11:** install from [ollama.com/download](https://ollama.com/download)
  and launch it once so the background server listens on
  `http://127.0.0.1:11434`.
- **macOS:** install from [ollama.com/download](https://ollama.com/download) or
  `brew install ollama`, then open the app so the server is running.
- **Linux:** `curl -fsSL https://ollama.com/install.sh | sh`, then confirm with
  `systemctl status ollama` (or run `ollama serve` manually).

Confirm the server responds before involving sayclick:

```bash
curl http://127.0.0.1:11434/api/tags
```

### 2. Pull a vision model (or two)

sayclick's defaults are `qwen2.5vl:7b` for planning and `qwen2.5vl:3b` for the
fast path. Both are vision-language models that fit on consumer hardware; exact
download sizes depend on quantization, so expect a few gigabytes each.

```bash
ollama pull qwen2.5vl:7b
ollama pull qwen2.5vl:3b
ollama list
```

If your machine cannot hold two models in memory at once, use the same model for
both roles (Ollama will reuse the loaded weights):

```bash
export SAYCLICK_FAST_MODEL=qwen2.5vl:7b   # PowerShell: $env:SAYCLICK_FAST_MODEL = "qwen2.5vl:7b"
```

If you have a larger GPU, try a bigger planner such as a 32B-class vision model
and keep a small model on the fast path. Larger models plan better; small ones
answer faster, which matters most for the per-action loop.

### 3. Verify and run

```bash
sayclick doctor                                  # checks backend, key, base URL
sayclick plan "Summarize the open browser tab" --backend ollama   # text-only smoke test
sayclick run "Open the demo folder and verify the results" --backend ollama
sayclick run "Open the demo folder and verify the results" --backend ollama --live
```

The first `run` without `--live` is a dry-run: the model sees real frames and
its actions are validated and traced, but nothing is clicked. Local calls are
slower than cloud calls, so if requests time out raise the timeout:

```bash
SAYCLICK_REQUEST_TIMEOUT_S=120 sayclick run "..." --backend ollama --live
```

**Remote Ollama.** To use an Ollama server on another machine, set
`SAYCLICK_OLLAMA_BASE_URL=http://gpu-box.lan:11434`. If that server sits behind
an authenticating proxy, also set `OLLAMA_API_KEY`. Remember that frames will
then leave your computer and travel to that host. Ollama's cloud models are not
supported through this backend; it targets your own server's `/api/chat`.

**Recommended models**

| Role | Model | Why |
| --- | --- | --- |
| Planner | `qwen2.5vl:7b` (default), or a 32B-class VL model on strong GPUs | Plans benefit from reasoning over the first screenshot |
| Fast path | `qwen2.5vl:3b` (default) | Low latency per action, good grounding for buttons and fields |

## Recipe: OpenAI-compatible endpoints

One adapter covers OpenAI itself and any server that implements the OpenAI chat
completions API with image inputs. It sends `model`, `messages` (a system
message plus a user message containing text and an `image_url` data URL),
`temperature: 0`, and `max_tokens`. Set the backend to `openai`, point
`SAYCLICK_BASE_URL` at the provider, and name the models.

### OpenAI

```powershell
# Windows 11 (PowerShell)
$env:OPENAI_API_KEY = "sk-..."
$env:SAYCLICK_BACKEND = "openai"
sayclick run "Tidy up the loose files on my Desktop" --dry-run
```

```bash
# macOS / Linux
export OPENAI_API_KEY="sk-..."
sayclick run "Tidy up the loose files on my Desktop" --backend openai
```

Defaults: planner `gpt-4.1-mini`, fast `gpt-4.1-nano`, base URL
`https://api.openai.com/v1`. Any vision-capable chat model you have access to
works as an override, for example:

```bash
SAYCLICK_PLANNER_MODEL=gpt-4.1 SAYCLICK_FAST_MODEL=gpt-4.1-mini sayclick run "..." --backend openai
```

### DeepSeek

DeepSeek exposes an OpenAI-compatible Chat Completions API at
`https://api.deepseek.com`, and as of December 2026 its `deepseek-flash` model
accepts image inputs in the standard `image_url` content-block format. Use
`deepseek-flash` for both roles unless your account has another model that
documents image input.

```bash
export SAYCLICK_API_KEY="sk-..."            # your DeepSeek key; keeps OPENAI_API_KEY untouched
export SAYCLICK_BACKEND=openai
export SAYCLICK_BASE_URL="https://api.deepseek.com"
export SAYCLICK_PLANNER_MODEL="deepseek-flash"
export SAYCLICK_FAST_MODEL="deepseek-flash"

sayclick plan "File the Q4 report in the Done folder"     # text-only smoke test
sayclick run "File the Q4 report in the Done folder"      # dry-run
```

Windows 11 equivalent:

```powershell
$env:SAYCLICK_API_KEY = "sk-..."
$env:SAYCLICK_BACKEND = "openai"
$env:SAYCLICK_BASE_URL = "https://api.deepseek.com"
$env:SAYCLICK_PLANNER_MODEL = "deepseek-flash"
$env:SAYCLICK_FAST_MODEL = "deepseek-flash"
sayclick run "File the Q4 report in the Done folder"
```

`SAYCLICK_API_KEY` is used because the `openai` backend checks
`OPENAI_API_KEY` first; setting the shared variable avoids mixing keys between
providers. DeepSeek also offers an Anthropic-compatible endpoint at
`https://api.deepseek.com/anthropic`; if you prefer that path, select
`--backend anthropic` with `SAYCLICK_ANTHROPIC_BASE_URL` and
`SAYCLICK_PLANNER_MODEL` / `SAYCLICK_FAST_MODEL` set to `deepseek-flash`.

### Qwen (Alibaba Cloud Model Studio)

Qwen-VL models are served through Model Studio's OpenAI-compatible mode. Use
the endpoint for your region; API keys are region-bound, so create the key in
the same region as the base URL.

```bash
export SAYCLICK_API_KEY="sk-..."            # your Model Studio (DashScope) API key
export SAYCLICK_BACKEND=openai
export SAYCLICK_BASE_URL="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
export SAYCLICK_PLANNER_MODEL="qwen3-vl-plus"
export SAYCLICK_FAST_MODEL="qwen-vl-plus"
sayclick run "Clean up the sales spreadsheet and save a copy"
```

| Region | Base URL |
| --- | --- |
| Singapore (international) | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` |
| China (Beijing) | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| Dedicated workspace domains | `https://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1` and the equivalent Beijing domain; Alibaba recommends these newer domains |

Notes from Alibaba's documentation as of December 2026: the older
`dashscope*.aliyuncs.com` domains still work; model availability and retirement
dates vary by region and model (for example, `qwen3-vl-plus` has a published
retirement date of March 1, 2027). Check the Model Studio console for the
current vision model list and pick a planner and fast model from it. Setting
`SAYCLICK_FAST_MODEL` to the same value as the planner always works; the pair
above is simply a cost-saving default.

### Local OpenAI-compatible servers

LM Studio, vLLM, llama.cpp server, and local gateways need no key when bound to
loopback:

```bash
# LM Studio
export SAYCLICK_BACKEND=openai
export SAYCLICK_BASE_URL="http://127.0.0.1:1234/v1"
export SAYCLICK_PLANNER_MODEL="<model id shown in LM Studio>"
export SAYCLICK_FAST_MODEL="<model id shown in LM Studio>"
sayclick run "Your goal" --dry-run
```

Use `http://127.0.0.1:8000/v1` for vLLM and `http://127.0.0.1:8080/v1` for
llama.cpp server (adjust to your port). The model must accept OpenAI-style
image content blocks; chat-only models will answer without seeing the screen
and are not suitable for `run`.

### Routers and other providers

Any router that speaks the OpenAI chat-completions format works the same way:
set `SAYCLICK_BASE_URL` to its `/v1` endpoint, put its key in
`SAYCLICK_API_KEY`, and use the provider's prefixed model IDs for
`SAYCLICK_PLANNER_MODEL` and `SAYCLICK_FAST_MODEL`. OpenRouter
(`https://openrouter.ai/api/v1`) is the common example. If the router requires
extra headers beyond `Authorization: Bearer`, sayclick 0.1.0 cannot add them;
place a thin local proxy in front and point sayclick at that.

## Recipe: Anthropic

The Anthropic backend uses the Messages API (`/v1/messages`), sends the frame
as a base64 image content block before the text prompt, sets `temperature: 0`,
and includes the `anthropic-version: 2023-06-01` header.

```powershell
# Windows 11 (PowerShell)
$env:ANTHROPIC_API_KEY = "sk-ant-..."
$env:SAYCLICK_BACKEND = "anthropic"
sayclick run "Turn the slide on screen into structured study notes" --dry-run
```

```bash
# macOS / Linux
export ANTHROPIC_API_KEY="sk-ant-..."
sayclick run "Turn the slide on screen into structured study notes" --backend anthropic
```

Defaults: planner `claude-sonnet-4-5`, fast `claude-haiku-4-5`, base URL
`https://api.anthropic.com`. To route through a gateway or proxy, set
`SAYCLICK_ANTHROPIC_BASE_URL` (or `SAYCLICK_BASE_URL`) to the proxy root;
sayclick appends `/v1/messages` unless the URL already ends in `/v1` or
`/v1/messages`. A gateway key must be placed in `ANTHROPIC_API_KEY`, because the
Anthropic adapter refuses to start without a non-empty key.

To use a stronger planner and a cheaper fast path:

```bash
SAYCLICK_PLANNER_MODEL=claude-sonnet-4-5 SAYCLICK_FAST_MODEL=claude-haiku-4-5 \
  sayclick run "..." --backend anthropic --live
```

## Choosing planner and fast-path models

sayclick splits the work between two model roles on the same backend. They have
different jobs, so they reward different strengths.

| | Planner | Fast path |
| --- | --- | --- |
| Called | Once per run | Once per micro-action, plus final verification |
| Sees | The goal and the initial frame | The goal, plan summary, success criteria, current milestone, hint, attempt count, previous result, and a fresh frame |
| Returns | A JSON plan: restated goal, summary, success criteria, up to `max_plan_steps` milestones with optional action hints | One JSON action (`move`, `click`, `scroll`, `wait`, `type`, `key`, `done`) with a required `reason` and `step_complete` flag |
| Most important traits | Multi-step reasoning, following a strict schema, safety judgment | Visual grounding of coordinates, speed, low cost, strict JSON reliability |
| Typical choice | Larger "mini" or "sonnet" class vision model | Smaller "nano", "haiku", "flash", or 3B vision model |

Practical pairings:

| Backend | Planner | Fast path | Notes |
| --- | --- | --- | --- |
| `openai` | `gpt-4.1-mini` | `gpt-4.1-nano` | Built-in defaults; good cost/capability balance |
| `openai` + DeepSeek | `deepseek-flash` | `deepseek-flash` | DeepSeek documents image input on `deepseek-flash` |
| `openai` + Qwen | `qwen3-vl-plus` | `qwen-vl-plus` | Verify current model availability in your region |
| `anthropic` | `claude-sonnet-4-5` | `claude-haiku-4-5` | Built-in defaults |
| `ollama` | `qwen2.5vl:7b` | `qwen2.5vl:3b` | Built-in defaults; set both to the 7B if RAM is tight |
| `mock` | `mock-planner` | `mock-fast` | Fixed simulator, dry-run only |

Every `run` sends a screenshot to both roles, so both models must accept
images. Text-only models only make sense for `sayclick plan "..."`, which
attaches no frame. If a model is flaky about JSON, sayclick's repair loop sends
up to `max_retries` (default 2) text-only correction prompts before giving up
with `ModelFormatError`. Lower temperatures are already forced in the request
payloads; there is no temperature setting to tune.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Missing API key for backend 'openai'` | No key in the environment for a non-loopback base URL | Export `OPENAI_API_KEY` or `SAYCLICK_API_KEY`, or switch to `--mock` |
| `... rejected the request (HTTP 401): ...` | Wrong, revoked, or region-mismatched key | Check the key and that it belongs to the same provider/region as the base URL |
| `network error ... (url: ...)` after retries | Server not running, wrong port, firewall, or DNS | For Ollama run `curl http://127.0.0.1:11434/api/tags`; confirm the base URL path |
| Malformed response: missing `message.content` (Ollama) | Wrong endpoint or a proxy that does not speak Ollama's native API | Use `http://127.0.0.1:11434` for Ollama; use `--backend openai` for OpenAI-compatible servers |
| HTTP 404 from a provider | Base URL includes `/chat/completions`, or misses `/v1` where the provider expects it | Set the base URL to the provider's documented root, e.g. `https://api.openai.com/v1`, `https://api.deepseek.com`, `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` |
| Model says it cannot see images, or returns 400 about image content | Text-only model selected | Choose a vision-capable model for both planner and fast path |
| `could not produce valid JSON after 3 attempt(s)` | Model ignores JSON instructions even after repair | Try `sayclick plan "..."` to isolate; switch to a stronger or more instruction-following model |
| Ollama request times out | Local model slower than `request_timeout_s` | Raise `SAYCLICK_REQUEST_TIMEOUT_S` (up to 300) or use a smaller fast model |
| Key works in one terminal, not another | Exported only for that session | Persist it in your shell profile or use `setx` on Windows, then open a new terminal |

Run `sayclick doctor` after any change. It prints the resolved backend, both
model names, the base URL, whether a key was found and from which variable, and
each capture, audio, and input check.
