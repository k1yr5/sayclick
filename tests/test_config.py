"""Configuration loading: defaults, TOML, env precedence, validation, fallback parser."""

from __future__ import annotations

from pathlib import Path

import pytest

from sayclick.config import (
    Config,
    fallback_parse_toml,
    load_config,
    parse_toml_text,
)
from sayclick.errors import ConfigError

SAMPLE_TOML = """
# Sample sayclick configuration
[model]
backend = "openai"
planner = "planner-x"
fast = "fast-y"
openai_base_url = "http://localhost:9000/v1/"
anthropic_base_url = "https://anthropic.example"
ollama_base_url = "http://127.0.0.1:11434/"

[hotkeys]
kill_switch = "F9"

[capture]
fps = 4.5
max_width = 1024
jpeg_quality = 80

[agent]
max_steps = 5
max_plan_steps = 4
micro_steps_per_plan_step = 2
dry_run = false
settle_ms = 50
trace_dir = "artifacts/traces"
request_timeout_s = 12.5
max_retries = 1
"""


def test_defaults(tmp_path: Path) -> None:
    cfg = load_config(env={}, cwd=tmp_path)
    assert cfg.backend == "mock"
    assert cfg.config_path is None
    assert cfg.planner_model is None and cfg.fast_model is None
    assert cfg.planner_model_for() == "mock-planner"
    assert cfg.fast_model_for() == "mock-fast"
    assert cfg.planner_model_for("openai") == "gpt-4.1-mini"
    assert cfg.fast_model_for("openai") == "gpt-4.1-nano"
    assert cfg.planner_model_for("anthropic") == "claude-sonnet-4-5"
    assert cfg.fast_model_for("anthropic") == "claude-haiku-4-5"
    assert cfg.planner_model_for("ollama") == "qwen2.5vl:7b"
    assert cfg.fast_model_for("ollama") == "qwen2.5vl:3b"
    assert cfg.base_url_for("openai") == "https://api.openai.com/v1"
    assert cfg.base_url_for("anthropic") == "https://api.anthropic.com"
    assert cfg.base_url_for("ollama") == "http://127.0.0.1:11434"
    assert cfg.base_url_for("mock") == ""
    assert cfg.dry_run is True
    assert cfg.fps == 2.0
    assert cfg.max_width == 1280
    assert cfg.jpeg_quality == 70
    assert cfg.kill_switch == "esc"
    assert cfg.max_steps == 12
    assert cfg.max_plan_steps == 8
    assert cfg.micro_steps_per_plan_step == 3
    assert cfg.settle_ms == 250
    assert cfg.trace_dir == "traces"
    assert cfg.request_timeout_s == 30.0
    assert cfg.max_retries == 2
    assert cfg.api_key is None
    assert cfg.requires_api_key() is False


def test_toml_sections_are_applied(tmp_path: Path) -> None:
    path = tmp_path / "sayclick.toml"
    path.write_text(SAMPLE_TOML, encoding="utf-8")
    cfg = load_config(env={}, cwd=tmp_path)
    assert cfg.config_path == str(path)
    assert cfg.backend == "openai"
    assert cfg.planner_model == "planner-x"
    assert cfg.fast_model == "fast-y"
    assert cfg.planner_model_for("openai") == "planner-x"
    assert cfg.fast_model_for("openai") == "fast-y"
    assert cfg.openai_base_url == "http://localhost:9000/v1"
    assert cfg.anthropic_base_url == "https://anthropic.example"
    assert cfg.ollama_base_url == "http://127.0.0.1:11434"
    assert cfg.base_url_for("openai") == "http://localhost:9000/v1"
    assert cfg.kill_switch == "f9"
    assert cfg.fps == 4.5
    assert cfg.max_width == 1024
    assert cfg.jpeg_quality == 80
    assert cfg.max_steps == 5
    assert cfg.max_plan_steps == 4
    assert cfg.micro_steps_per_plan_step == 2
    assert cfg.dry_run is False
    assert cfg.settle_ms == 50
    assert cfg.trace_dir == "artifacts/traces"
    assert cfg.request_timeout_s == 12.5
    assert cfg.max_retries == 1
    # localhost OpenAI-compatible base URL does not require a key
    assert cfg.requires_api_key("openai") is False


def test_env_overrides_toml(tmp_path: Path) -> None:
    (tmp_path / "sayclick.toml").write_text(SAMPLE_TOML, encoding="utf-8")
    env = {
        "SAYCLICK_BACKEND": "ollama",
        "SAYCLICK_OLLAMA_BASE_URL": "http://127.0.0.1:11500/",
        "SAYCLICK_PLANNER_MODEL": "llava:13b",
        "SAYCLICK_FAST_MODEL": "llava:7b",
        "SAYCLICK_FPS": "3",
        "SAYCLICK_MAX_WIDTH": "800",
        "SAYCLICK_JPEG_QUALITY": "55",
        "SAYCLICK_KILL_SWITCH": "F10",
        "SAYCLICK_MAX_STEPS": "9",
        "SAYCLICK_MAX_PLAN_STEPS": "6",
        "SAYCLICK_MICRO_STEPS_PER_PLAN_STEP": "2",
        "SAYCLICK_DRY_RUN": "false",
        "SAYCLICK_SETTLE_MS": "10",
        "SAYCLICK_TRACE_DIR": "out",
        "SAYCLICK_REQUEST_TIMEOUT_S": "9.5",
        "SAYCLICK_MAX_RETRIES": "0",
    }
    cfg = load_config(env=env, cwd=tmp_path)
    assert cfg.backend == "ollama"
    assert cfg.planner_model == "llava:13b"
    assert cfg.fast_model == "llava:7b"
    assert cfg.base_url_for() == "http://127.0.0.1:11500"
    assert cfg.base_url_for("ollama") == "http://127.0.0.1:11500"
    assert cfg.fps == 3.0
    assert cfg.max_width == 800
    assert cfg.jpeg_quality == 55
    assert cfg.kill_switch == "f10"
    assert cfg.max_steps == 9
    assert cfg.max_plan_steps == 6
    assert cfg.micro_steps_per_plan_step == 2
    assert cfg.dry_run is False
    assert cfg.settle_ms == 10
    assert cfg.trace_dir == "out"
    assert cfg.request_timeout_s == 9.5
    assert cfg.max_retries == 0
    assert cfg.requires_api_key() is False  # ollama never requires a key


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on"])
def test_dry_run_env_truthy(tmp_path: Path, value: str) -> None:
    assert load_config(env={"SAYCLICK_DRY_RUN": value}, cwd=tmp_path).dry_run is True


@pytest.mark.parametrize("value", ["0", "false", "FALSE", "no", "off"])
def test_dry_run_env_falsy(tmp_path: Path, value: str) -> None:
    assert load_config(env={"SAYCLICK_DRY_RUN": value}, cwd=tmp_path).dry_run is False


def test_api_key_resolution_and_backend_switching(tmp_path: Path) -> None:
    cfg = load_config(env={}, cwd=tmp_path)
    env = {"OPENAI_API_KEY": "sk-openai", "SAYCLICK_API_KEY": "sk-generic"}
    openai = cfg.with_backend("openai", env=env)
    assert openai.backend == "openai"
    assert openai.api_key == "sk-openai"
    assert openai.api_key_source == "OPENAI_API_KEY"
    assert openai.requires_api_key() is True
    assert openai.planner_model_for() == "gpt-4.1-mini"
    assert openai.fast_model_for() == "gpt-4.1-nano"

    anthropic = openai.with_backend("anthropic", env=env)
    assert anthropic.api_key == "sk-generic"
    assert anthropic.api_key_source == "SAYCLICK_API_KEY"
    assert anthropic.requires_api_key() is True
    assert anthropic.base_url_for() == "https://api.anthropic.com"

    ollama = openai.with_backend("ollama", env=env)
    assert ollama.api_key == "sk-generic"
    assert ollama.requires_api_key() is False

    mock = openai.with_backend("mock", env={})
    assert mock.api_key is None
    assert mock.requires_api_key() is False

    with pytest.raises(ConfigError, match="unsupported backend"):
        cfg.with_backend("gemini", env={})


def test_api_keys_loaded_from_env_for_active_backend(tmp_path: Path) -> None:
    openai = load_config(
        env={"SAYCLICK_BACKEND": "openai", "OPENAI_API_KEY": "sk-live"}, cwd=tmp_path
    )
    assert openai.backend == "openai"
    assert openai.api_key == "sk-live"
    assert openai.api_key_source == "OPENAI_API_KEY"
    assert openai.requires_api_key() is True

    missing = load_config(env={"SAYCLICK_BACKEND": "openai"}, cwd=tmp_path)
    assert missing.api_key is None
    assert missing.requires_api_key() is True

    generic = load_config(
        env={"SAYCLICK_BACKEND": "anthropic", "SAYCLICK_API_KEY": "sk-generic"}, cwd=tmp_path
    )
    assert generic.api_key == "sk-generic"
    assert generic.api_key_source == "SAYCLICK_API_KEY"


def test_api_key_is_hidden_from_repr(tmp_path: Path) -> None:
    cfg = load_config(
        env={"SAYCLICK_BACKEND": "openai", "OPENAI_API_KEY": "sk-very-secret"}, cwd=tmp_path
    )
    assert "sk-very-secret" not in repr(cfg)
    assert "OPENAI_API_KEY" not in repr(cfg)


def test_local_openai_endpoints_do_not_require_a_key(tmp_path: Path) -> None:
    cfg = load_config(
        env={"SAYCLICK_BACKEND": "openai", "SAYCLICK_OPENAI_BASE_URL": "http://127.0.0.1:8080/v1"},
        cwd=tmp_path,
    )
    assert cfg.requires_api_key() is False
    assert cfg.base_url_for() == "http://127.0.0.1:8080/v1"
    remote = load_config(
        env={"SAYCLICK_BACKEND": "openai", "SAYCLICK_OPENAI_BASE_URL": "https://api.example.com/v1"},
        cwd=tmp_path,
    )
    assert remote.requires_api_key() is True
    generic_local = load_config(
        env={"SAYCLICK_BACKEND": "openai", "SAYCLICK_BASE_URL": "http://localhost:9000"},
        cwd=tmp_path,
    )
    assert generic_local.requires_api_key() is False
    assert generic_local.base_url_for() == "http://localhost:9000"
    anthropic_local = load_config(
        env={"SAYCLICK_BACKEND": "anthropic", "SAYCLICK_BASE_URL": "http://localhost:9000"},
        cwd=tmp_path,
    )
    assert anthropic_local.requires_api_key() is True  # adapter needs a non-empty key placeholder


def test_base_url_override_precedence(tmp_path: Path) -> None:
    cfg = load_config(
        env={
            "SAYCLICK_BASE_URL": "http://first.example/v1",
            "SAYCLICK_API_BASE_URL": "http://second.example/v1/",
            "SAYCLICK_OPENAI_BASE_URL": "http://openai.example/v1",
        },
        cwd=tmp_path,
    )
    assert cfg.base_url == "http://second.example/v1"
    assert cfg.base_url_for("openai") == "http://second.example/v1"
    assert cfg.base_url_for("ollama") == "http://second.example/v1"

    provider_only = load_config(
        env={"SAYCLICK_OPENAI_BASE_URL": "http://openai.example/v1/"}, cwd=tmp_path
    )
    assert provider_only.base_url is None
    assert provider_only.base_url_for("openai") == "http://openai.example/v1"
    assert provider_only.base_url_for("ollama") == "http://127.0.0.1:11434"

    toml_generic = tmp_path / "generic.toml"
    toml_generic.write_text(
        '[model]\nbackend = "ollama"\nbase_url = "http://generic.example:1234/"\n',
        encoding="utf-8",
    )
    cfg2 = load_config(path=str(toml_generic), env={}, cwd=tmp_path)
    assert cfg2.base_url_for("ollama") == "http://generic.example:1234"
    assert cfg2.base_url_for("openai") == "http://generic.example:1234"


@pytest.mark.parametrize(
    ("env", "match"),
    [
        ({"SAYCLICK_BACKEND": "gemini"}, "unsupported backend"),
        ({"SAYCLICK_BACKEND": "  "}, "backend must be one of"),
        ({"SAYCLICK_FPS": "0"}, "fps must be between"),
        ({"SAYCLICK_FPS": "31"}, "fps must be between"),
        ({"SAYCLICK_FPS": "fast"}, "must be a number"),
        ({"SAYCLICK_FPS": "nan"}, "must be finite"),
        ({"SAYCLICK_MAX_WIDTH": "10"}, "max width must be between"),
        ({"SAYCLICK_MAX_WIDTH": "1.5"}, "must be an integer"),
        ({"SAYCLICK_MAX_STEPS": "3_"}, "must be an integer"),
        ({"SAYCLICK_MAX_STEPS": "1__0"}, "must be an integer"),
        ({"SAYCLICK_MAX_WIDTH": "+_800"}, "must be an integer"),
        ({"SAYCLICK_JPEG_QUALITY": "100"}, "jpeg quality must be between"),
        ({"SAYCLICK_MAX_STEPS": "0"}, "max steps must be between"),
        ({"SAYCLICK_MAX_STEPS": "201"}, "max steps must be between"),
        ({"SAYCLICK_MAX_PLAN_STEPS": "0"}, "max plan steps must be between"),
        ({"SAYCLICK_MICRO_STEPS_PER_PLAN_STEP": "11"}, "micro steps per plan step must be between"),
        ({"SAYCLICK_MAX_RETRIES": "-1"}, "max retries must be between"),
        ({"SAYCLICK_MAX_RETRIES": "6"}, "max retries must be between"),
        ({"SAYCLICK_SETTLE_MS": "10001"}, "settle ms must be between"),
        ({"SAYCLICK_REQUEST_TIMEOUT_S": "0"}, "request timeout s must be between"),
        ({"SAYCLICK_REQUEST_TIMEOUT_S": "301"}, "request timeout s must be between"),
        ({"SAYCLICK_DRY_RUN": "maybe"}, "must be a boolean"),
        ({"SAYCLICK_KILL_SWITCH": "ctrl+q"}, "unsupported kill switch hotkey"),
        ({"SAYCLICK_OPENAI_BASE_URL": "ftp://example.com"}, "must be an http\\(s\\) URL"),
        ({"SAYCLICK_ANTHROPIC_BASE_URL": "not a url"}, "must be an http\\(s\\) URL"),
        ({"SAYCLICK_OLLAMA_BASE_URL": ""}, "must be a non-empty http\\(s\\) URL"),
        ({"SAYCLICK_FAST_MODEL": "   "}, "fast_model must be a non-empty string"),
        ({"SAYCLICK_PLANNER_MODEL": ""}, "planner_model must be a non-empty string"),
        ({"SAYCLICK_TRACE_DIR": "   "}, "trace_dir must be a non-empty path"),
        ({"SAYCLICK_BASE_URL": "ws://example.com"}, "must be an http\\(s\\) URL"),
    ],
)
def test_invalid_env_values_raise_config_error(tmp_path: Path, env: dict, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        load_config(env=env, cwd=tmp_path)


@pytest.mark.parametrize(
    ("toml", "match"),
    [
        ('[model]\nbackend = "gemini"\n', "unsupported backend"),
        ('[model]\nplannerr = "x"\n', "Unknown config key \\[model\\].plannerr"),
        ('[server]\nport = 1\n', "Unknown config section \\[server\\]"),
        ('backend = "mock"\n', "Unknown top-level key 'backend'"),
        ('[model]\n[model]\nbackend = "mock"\n', "Invalid TOML"),
        ('[capture]\nfps = "fast"\n', "fps must be a finite number"),
        ("[capture]\nfps = true\n", "fps must be a finite number"),
        ("[agent]\nmax_steps = 3.5\n", "max steps must be an integer"),
        ("[agent]\ndry_run = 1\n", "dry_run must be true or false"),
        ('[hotkeys]\nkill_switch = "F99"\n', "unsupported kill switch hotkey"),
        ('[model.extra]\na = 1\n', "Unknown config key \\[model\\].extra"),
        ('[model]\nopenai_base_url = "ftp://x"\n', "must be an http\\(s\\) URL"),
        ("[agent]\nmax_steps = 0\n", "max steps must be between"),
        ("[capture]\nmax_width = 100\n", "max width must be between"),
    ],
)
def test_invalid_toml_values_raise_config_error(tmp_path: Path, toml: str, match: str) -> None:
    (tmp_path / "sayclick.toml").write_text(toml, encoding="utf-8")
    with pytest.raises(ConfigError, match=match):
        load_config(env={}, cwd=tmp_path)


def test_config_path_discovery_and_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwd_dir = tmp_path / "work"
    cwd_dir.mkdir()
    (cwd_dir / "sayclick.toml").write_text("[agent]\nmax_steps = 3\n", encoding="utf-8")
    auto = load_config(env={}, cwd=cwd_dir)
    assert auto.config_path == str(cwd_dir / "sayclick.toml")
    assert auto.max_steps == 3

    env_file = tmp_path / "env.toml"
    env_file.write_text("[agent]\nmax_steps = 7\n", encoding="utf-8")
    from_env = load_config(env={"SAYCLICK_CONFIG": str(env_file)}, cwd=cwd_dir)
    assert from_env.config_path == str(env_file)
    assert from_env.max_steps == 7

    explicit = tmp_path / "explicit.toml"
    explicit.write_text("[agent]\nmax_steps = 9\n", encoding="utf-8")
    cfg = load_config(
        path=str(explicit), env={"SAYCLICK_CONFIG": str(env_file)}, cwd=cwd_dir
    )
    assert cfg.config_path == str(explicit)
    assert cfg.max_steps == 9

    with pytest.raises(ConfigError, match="Config file not found"):
        load_config(path=str(tmp_path / "nope.toml"), env={}, cwd=cwd_dir)
    with pytest.raises(ConfigError, match="SAYCLICK_CONFIG not found"):
        load_config(env={"SAYCLICK_CONFIG": str(tmp_path / "nope.toml")}, cwd=tmp_path)

    monkeypatch.chdir(cwd_dir)
    cwd_cfg = load_config(env={})
    assert Path(cwd_cfg.config_path).resolve() == (cwd_dir / "sayclick.toml").resolve()


def test_default_missing_config_is_fine(tmp_path: Path) -> None:
    cfg = load_config(path=None, env={}, cwd=tmp_path)
    assert cfg.config_path is None
    assert cfg.backend == "mock"


def test_fallback_parser_matches_tomllib_and_handles_scalars() -> None:
    text = """
    # comment
    [model]
    backend = "mock"  # trailing comment
    planner = "model # not a comment"
    literal = 'C:\\Users\\demo'
    escaped = "line\\nbreak \\"quoted\\""

    [capture]
    fps = 2.5e1
    max_width = 1_280
    enabled = true
    disabled = false
    missing = false
    items = ["a", 'b', 3, true, [1, 2]]
    """
    parsed = parse_toml_text(text)
    fallback = parse_toml_text(text, force_fallback=True)
    assert fallback == parsed
    assert fallback["model"]["planner"] == "model # not a comment"
    assert fallback["model"]["literal"] == "C:\\Users\\demo"
    assert fallback["model"]["escaped"] == 'line\nbreak "quoted"'
    assert fallback["capture"]["fps"] == 25.0
    assert fallback["capture"]["max_width"] == 1280
    assert fallback["capture"]["enabled"] is True
    assert fallback["capture"]["disabled"] is False
    assert fallback["capture"]["items"] == ["a", "b", 3, True, [1, 2]]


def test_fallback_parser_handles_bom_and_blank_lines() -> None:
    data = fallback_parse_toml("\ufeff# hi\n\n[agent]\nmax_steps = 4\n")
    assert data == {"agent": {"max_steps": 4}}


def test_fallback_parser_sample_matches_tomllib() -> None:
    assert fallback_parse_toml(SAMPLE_TOML) == parse_toml_text(SAMPLE_TOML)


def test_fallback_parser_numeric_literals_match_tomllib() -> None:
    accepted = [
        "n = 0",
        "n = +0",
        "n = -0",
        "n = 1_000",
        "n = 0.0",
        "n = -0.0",
        "n = 0e0",
        "n = 1_0.5",
        "n = 1_000.000_1",
        "n = 1e+5",
        "n = 1_0e1_0",
    ]
    for text in accepted:
        assert fallback_parse_toml(text) == parse_toml_text(text), text


def test_fallback_parser_basic_string_escapes_match_tomllib() -> None:
    accepted = [
        r's = "\b\t\n\f\r\"\\"',
        r's = "\u00e9 \U0001F600"',
        r's = "\U0001f680"',
        "s = \"tab\tinside\"",
        r's = "plain \\ backslash"',
        r's = "\u0000"',
    ]
    for text in accepted:
        assert fallback_parse_toml(text) == parse_toml_text(text), text


def test_fallback_parser_multiline_arrays_match_tomllib() -> None:
    text = (
        "[capture]\n"
        "items = [\n"
        '  "a",  # comment inside the array\n'
        "  2,\n"
        "  [true, false],\n"
        "]\n"
        "escaped = [\n"
        '  "closing ] inside a string",\n'
        "  'literal # not a comment',\n"
        "]\n"
        "empty = [\n"
        "]\n"
    )
    data = fallback_parse_toml(text)
    assert data == parse_toml_text(text)
    assert data["capture"]["items"] == ["a", 2, [True, False]]
    assert data["capture"]["escaped"] == ["closing ] inside a string", "literal # not a comment"]
    assert data["capture"]["empty"] == []


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("[model]\nbackend = \n", "missing value"),
        ('[model]\nbackend = "mock\n', "invalid string"),
        ('[model]\nbackend = "\\/"\n', "invalid string"),
        ('[model]\nbackend = "\\a"\n', "invalid string"),
        ('[model]\nbackend = "\\x41"\n', "invalid string"),
        ('[model]\nbackend = "\\u12"\n', "invalid string"),
        ('[model]\nbackend = "\\uD800"\n', "invalid string"),
        ('[model]\nbackend = "\\U00110000"\n', "invalid string"),
        ('[model]\nbackend = "a\x01b"\n', "invalid string"),
        ('[model]\nbackend = "ok" trailing\n', "invalid string"),
        ("[model]\nbackend = 'unterminated\n", "invalid literal string"),
        ("[model]\nbackend = mock\n", "unsupported TOML value"),
        ("[model]\nbackend = {a = 1}\n", "unsupported TOML value"),
        ("[model\nbackend = 1\n", "invalid table header"),
        ("[model]\nthis is not an assignment\n", "expected 'key = value'"),
        ("[model]\nbad key = 1\n", "invalid key"),
        ("[model]\nx = 1\nx = 2\n", "duplicate key"),
        ("[model]\nx = 1\n[model]\ny = 2\n", "duplicate table"),
        ("[capture]\nitems = [1, 2\n", "unterminated array"),
        ("[capture]\nitems = [1]]\n", "unexpected .* in array"),
        ("[capture]\nitems = " + "[" * 33 + "1" + "]" * 33 + "\n", "nested too deeply"),
        ("[capture]\nn = " + "9" * 5000 + "\n", "too-large integer"),
        ("[bad.name]\n", "invalid table name"),
        ("[capture]\nitems = [1, \"two]\n", "unterminated string"),
        ("[capture]\nitems = [\n  1,\n", "unterminated array"),
        ('[capture]\nitems = [\n  "a\n]\n', "unterminated string"),
        ("[capture]\nn = 1__2\n", "invalid integer"),
        ("[capture]\nn = 01\n", "invalid integer"),
        ("[capture]\nn = 0_0\n", "invalid integer"),
        ("[capture]\nn = +01\n", "invalid integer"),
        ("[capture]\nn = 01.5\n", "invalid float"),
        ("[capture]\nn = 1.5_\n", "invalid float"),
        ("[capture]\nn = 1_.5\n", "invalid float"),
        ("[capture]\nn = 1e5_\n", "invalid float"),
        ("[capture]\nn = 1_e5\n", "invalid float"),
        ("[capture]\nn = 1.2.3\n", "unsupported TOML value"),
        ("[[model]]\n", "invalid table header"),
    ],
)
def test_fallback_parser_errors(text: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        fallback_parse_toml(text, "test.toml")


def test_fallback_parser_parses_config_into_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sayclick.config as config_module

    monkeypatch.setattr(
        config_module, "parse_toml_text", lambda text, source="<config>": fallback_parse_toml(text, source)
    )
    (tmp_path / "sayclick.toml").write_text(SAMPLE_TOML, encoding="utf-8")
    cfg = load_config(env={}, cwd=tmp_path)
    assert cfg.backend == "openai"
    assert cfg.kill_switch == "f9"
    assert cfg.max_steps == 5
    assert cfg.openai_base_url == "http://localhost:9000/v1"


def test_env_integer_values_allow_single_digit_separators(tmp_path: Path) -> None:
    cfg = load_config(env={"SAYCLICK_MAX_STEPS": "1_2", "SAYCLICK_MAX_WIDTH": "8_00"}, cwd=tmp_path)
    assert cfg.max_steps == 12
    assert cfg.max_width == 800


def test_config_can_be_constructed_manually() -> None:
    cfg = Config(backend="openai", base_url="http://127.0.0.1:9999/v1", api_key="test-key")
    assert cfg.base_url_for() == "http://127.0.0.1:9999/v1"
    assert cfg.requires_api_key() is False
    assert cfg.planner_model_for() == "gpt-4.1-mini"


def test_shipped_example_configs_are_valid(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]

    template = load_config(path=str(root / "sayclick.example.toml"), env={}, cwd=tmp_path)
    assert template.backend == "mock"
    assert template.dry_run is True
    assert template.kill_switch == "esc"
    assert template.planner_model is None and template.fast_model is None
    assert template.max_steps == 12
    assert template.base_url_for("openai") == "https://api.openai.com/v1"

    ollama = load_config(path=str(root / "examples" / "sayclick.toml"), env={}, cwd=tmp_path)
    assert ollama.backend == "ollama"
    assert ollama.dry_run is True
    assert ollama.planner_model == "qwen2.5vl:7b"
    assert ollama.fast_model == "qwen2.5vl:3b"
    assert ollama.base_url_for() == "http://127.0.0.1:11434"
    assert ollama.request_timeout_s == 120.0
    assert ollama.trace_dir == "traces/ollama"
    assert ollama.requires_api_key() is False
    # The examples must also parse with the Python 3.10 fallback parser.
    for path in (root / "sayclick.example.toml", root / "examples" / "sayclick.toml"):
        assert fallback_parse_toml(path.read_text(encoding="utf-8"), str(path))
