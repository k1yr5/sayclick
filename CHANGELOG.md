# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Nothing yet. Add your entries here under `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, or `Security` before opening a pull request.

### Fixed

- Loopback base URLs are now recognized only for `http`/`https` URLs with a valid port.
  Previously `is_loopback_url` looked at the hostname alone, so an address like
  `ftp://localhost/v1` or `http://localhost:notaport/v1` was treated as a keyless local
  endpoint instead of requiring an API key.
- `ModelFormatError` now carries `raw_output` through pickling: unpickled copies used to
  fall back to an empty string, so the model's raw reply was lost when the error crossed a
  process boundary.
- Linux audio probing now counts an ALSA card line only when it starts with ASCII
  digits and whitespace, so a line beginning with another Unicode digit no longer
  inflates the card count reported by `sayclick doctor`.
- Trace loading rejects negative `step_index` values (as well as booleans and
  non-integers) with a `TraceError`; a recorded `-1` used to pass validation and
  then print as `step 0` in replay output.
- `type` previews now stay within their preview length and cut on a JSON escape
  boundary, so non-ASCII text near the limit no longer ends in a broken fragment
  such as `caf\u00...` or produces an over-long preview line.
- Integer environment overrides (`SAYCLICK_MAX_STEPS`, `SAYCLICK_MAX_WIDTH`, ...) now reject
  malformed digit separators such as `3_`, `1__0` or `+1_`, the same way the bundled TOML
  parser does. The old check accepted any mix of digits and underscores, so `SAYCLICK_MAX_STEPS=3_`
  was silently read as `3`. Values like `1_2` (underscore between digits) still work.
- Trace replay now splits trace files on real line breaks only. `str.splitlines()` also
  breaks on U+2028, U+2029 and U+0085, which `TraceWriter` writes raw inside JSON strings
  (`ensure_ascii=False`), so a recorded `type` action or goal containing one of those
  characters made `load_trace` and `replay_trace` fail with `invalid JSON: Unterminated
  string`.
- The changelog no longer links `[Unreleased]` and `[0.1.0]` to the nonexistent `sayclick/sayclick` org, or to a `v0.1.0` tag that was never created; those links 404ed. The demo script end card now shows `github.com/k1yr5/sayclick`.
- The bundled fallback TOML parser now decodes basic strings with TOML's escape rules instead of `json.loads`: `\UXXXXXXXX` escapes and raw tabs are accepted, while JSON-only `\/` and surrogate escapes such as `\uD800` are rejected like `tomllib` does. Previously valid strings failed on Python 3.10 without `tomli`, and invalid ones slipped through.
- README links to the sibling projects `fleetdeck` and `pocketagent` are now absolute URLs. GitHub had been clamping `../../<repo>` to `/k1yr5/sayclick/<repo>`, which 404ed.
- The bundled fallback TOML parser (used when `tomllib`/`tomli` is not installed) now rejects malformed numeric literals the way `tomllib` does: leading zeros such as `01` or `00.5`, and underscores that do not sit between two digits such as `1.5_`, `1_.5` or `1_e5`. Previously it silently read them as valid numbers instead of raising a config error.
- The bundled fallback TOML parser now reads arrays that span several lines, as TOML allows: comments and newlines inside the brackets are skipped and a trailing comma before the closing `]` is accepted. Previously a multi-line array failed with `unterminated array` on Python 3.10 without `tomli`.

## [0.1.0] - 2026-12-25

First public release. Say it. It clicks.

### Added

- **Voice + screen agent loop**: describe a task by voice (or type it), let sayclick capture the screen, ask the configured model for the next step, and act on the desktop step by step until the goal is done.
- **Bring your own model**: pluggable backends for OpenAI-compatible endpoints, Anthropic, local Ollama models, and a deterministic `mock` backend for offline development, tests, and demos.
- **Dry-run mode**: validate a task end to end without moving the mouse or pressing keys. Dry-run still captures the screen (unless you use `--mock`), calls your model, and writes a JSONL trace, so every run can be reviewed before it touches the desktop.
- **Action executor with guardrails**: normalized coordinates resolved to full-resolution screen pixels and bounds-checked, `max_steps` and per-milestone budgets, and a configurable `Esc` kill switch polled before every action and during waits. There is no interactive confirmation gate in 0.1.0; dry-run review, prompts, budgets, and the kill switch are the safeguards.
- **Screen perception**: captures the primary display, downscales it to `max_width`, and sends it to vision-capable models so the agent can read on-screen text, buttons, and layout. Windows also has a pure-stdlib GDI capture fallback.
- **CLI-first workflow**: a single `sayclick` command with `doctor`, `run`, `plan`, `replay`, and `voice` subcommands plus flags for `--mock`, `--backend`, `--dry-run` / `--live`, `--max-steps`, `--trace`, `--json`, and `--config`.
- **Configuration via TOML and environment**: backend selection, model names, capture settings, and hotkeys come from `sayclick.toml` and `SAYCLICK_*` environment variables. API keys are read from environment variables only (sayclick does not parse `.env` files itself), so keys never live in the repository.
- **Trace logging**: each run records the goal, the model's chosen actions, reasons, pixel targets, and their results for debugging and for attaching redacted dry-run traces to bug reports.
- **Opt-in scenario recipes**: six ready-to-paste goals in `extras/recipes/` (browser research, form filling, spreadsheet cleanup, screenshot-to-notes, music DJ, desktop janitor), each with dry-run-first safety notes.
- **Community docs**: `README.md` quickstart, engineering docs in `docs/`, `SECURITY.md` threat model and reporting flow, Contributor Covenant 2.1 `CODE_OF_CONDUCT.md`, issue forms, and a pull request template.

### Security

- Prompts treat on-screen content (web pages, emails, documents) as untrusted data rather than instructions, and discourage destructive or credential-related actions unless the goal explicitly requires them. 0.1.0 has no interactive confirmation gate: review a dry-run first and keep the kill switch (`Esc`) ready during live runs.
- API keys are read only from the environment, sent only in request headers, never written to traces or logs, and never included in error output.
