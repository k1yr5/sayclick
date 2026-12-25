# Contributing to sayclick

Thanks for helping make a small, safe, model-agnostic computer-use agent.
Bug reports, new backends, demo GIFs, docs fixes, and benchmark traces are all
welcome.

## Ground rules

1. **Stdlib-first.** The runtime has zero required dependencies. Optional
   behavior belongs behind an extra in `pyproject.toml` (`desktop`, `voice`,
   `dev`) and must degrade to a clean error when missing.
2. **Safe by default.** Mock is always dry-run. Dry-run never initializes or
   calls a live input driver. Live input requires an explicit opt-in
   (`dry_run = false` or `--live`). Every action is validated before dispatch.
3. **No stubs, no TODOs.** Ship working code with tests, or leave the feature
   for the roadmap.
4. **Python 3.10+.** Use `from __future__ import annotations` if you need
   modern annotations. Do not add syntax or stdlib calls that require 3.11+.
5. **No secrets in the repo or in logs.** API keys live only in environment
   variables, are sent only in request headers, and must never appear in error
   messages, traces, transcripts, or test fixtures (use fake keys like
   `sk-test`).

## Development setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest -q
```

The test suite needs no API key, no microphone, no display, and no real mouse
or keyboard. Optional extras (`.[desktop]`, `.[voice]`) are not required to
run it. Network use in tests is limited to a localhost `http.server` fixture.

Useful smoke checks:

```bash
sayclick doctor
sayclick run "Open the demo folder and verify the three files" --mock
sayclick replay examples/mock-trace.jsonl
sayclick plan "Open the demo folder" --mock --json
```

## Project layout

| Path | Responsibility |
| --- | --- |
| `src/sayclick/cli.py` | Argument parsing, transcript formatting, exit codes |
| `src/sayclick/config.py` | `sayclick.toml` + env config, validation, fallback TOML parser |
| `src/sayclick/agent.py` | Core loop, budget, kill switch lifecycle, event streaming |
| `src/sayclick/planner.py` | Planner JSON schema and `Planner` (goal -> bounded plan) |
| `src/sayclick/fastpath.py` | Fast-path JSON schema and `FastPath` (one micro-action per tick) |
| `src/sayclick/parsing.py` | JSON extraction, repair prompt, retry loop |
| `src/sayclick/prompts.py` | System/user prompts for planner, fast-path, and repair |
| `src/sayclick/actions.py` | Action schema, coordinate conversion, descriptions |
| `src/sayclick/screen.py` | Pillow / Windows GDI capture, downscale, PNG, synthetic frame |
| `src/sayclick/perception.py` | Frame -> base64/data URL + summary adapter |
| `src/sayclick/executor.py` | Dry-run executor, live drivers (pyautogui/pynput/SendInput) |
| `src/sayclick/safety.py` | Kill switch (pynput listener or Windows polling) |
| `src/sayclick/trace.py` | JSONL writer, loader/validator, deterministic replay |
| `src/sayclick/backends/` | OpenAI-compatible, Anthropic, Ollama, mock, HTTP client |
| `src/sayclick/doctor.py` | Environment checks |
| `src/sayclick/audio.py`, `voice.py` | Optional local voice input |
| `tests/` | pytest suite with scripted backends, fake drivers, localhost HTTP |

## Making changes

### Adding or changing a backend

1. Subclass `Backend` in `src/sayclick/backends/` and implement
   `complete(request: ChatRequest) -> str`. Backends are transport only: return
   model text; structured parsing and repair live in `planner.py`/`fastpath.py`.
2. Use `HttpClient.post_json` so timeouts, retries, and clean errors stay
   consistent. Raise `BackendAuthError` for missing/rejected credentials and
   `BackendError` for transport/envelope failures.
3. Wire it in `backends/__init__.py:create_backend`, add defaults and key env
   names in `config.py`, and update `SUPPORTED_BACKENDS`.
4. Add request-shape, error, and retry tests against the localhost
   `http_server` fixture. Never require real provider credentials in tests.
5. Update the backend table and env documentation in `README.md` and
   `sayclick.example.toml`.

### Adding or changing config

Update the `Config` dataclass, `SECTION_KEYS`/`SECTION_ATTRS`, `ENV_OVERRIDES`,
validation ranges, `sayclick.example.toml`, README, and tests. Config
precedence is always: defaults < TOML < environment. Unknown TOML keys are
errors, not silently ignored.

### Changing the action schema or loop

- Update prompts (`prompts.py`), schema hints, `parse_action`, and
  `resolve_pixel` together.
- Coordinates from models are normalized `[0, 1]`; RGB capture is downscaled,
  but action pixels map to the full-resolution display (`original_width/height`).
- Bad JSON or invalid actions must go through the repair prompt, with bounded
  retries and a final clean `ModelFormatError`.
- Keep dry-run and trace/replay behavior symmetric: replay calls the same
  `parse_action` + `resolve_pixel` path as execution.
- Add or update tests for schema errors, bounds, budgets, kill switch, and
  trace events.

### Changing prompts

Prompts are product behavior. Explain the reason in the PR, keep JSON schemas
in sync with parsers, and avoid encouraging destructive actions or credential
entry. Tests assert key prompt fragments in `tests/test_parsing_repair.py`.

## Tests and quality bar

```bash
pytest -q
```

Before opening a PR:

- [ ] `pytest -q` passes locally (all platforms you can test; CI covers Linux
      and Windows on Python 3.10-3.13).
- [ ] `sayclick run "Open the demo folder" --mock` prints three `[DRY-RUN]`
      lines and ends with `[finish] completed`.
- [ ] New behavior has tests, including error paths.
- [ ] No secrets, API keys, personal paths, or real screenshots in diffs.
- [ ] Docs/examples updated when CLI, config, actions, or backends change.
- [ ] `python -m pip install -e ".[dev]"` still works; runtime stays
      dependency-free.

## Pull requests and commits

- Keep PRs focused and describe the user-visible change, tests run, and any
  safety implications.
- Conventional commit prefixes (`feat:`, `fix:`, `docs:`, `test:`, `chore:`)
  are appreciated but not required.
- For larger changes (new backends, action types, capture layers), open an
  issue first so the safety and schema design can be agreed on.

## Reporting bugs and security

Open a GitHub issue with the command you ran, config (redacted), Python
version, platform, and the relevant trace lines (redact goals and typed text if
sensitive). Never paste API keys, screenshots of private data, or full traces
from private desktops. If you believe you found a safety or security issue,
report it without exploit details in a minimal public issue so a private
channel can be arranged.

## License

By contributing, you agree that your contributions are licensed under the MIT
License (see `LICENSE`).
