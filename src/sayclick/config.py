"""Configuration loading: defaults < sayclick.toml < environment variables."""

from __future__ import annotations

import ipaddress
import math
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit

from .errors import ConfigError
from .hotkeys import normalize_kill_key

SUPPORTED_BACKENDS: tuple[str, ...] = ("openai", "anthropic", "ollama", "mock")

DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "ollama": "http://127.0.0.1:11434",
    "mock": "",
}

DEFAULT_MODELS: dict[str, tuple[str, str]] = {
    "openai": ("gpt-4.1-mini", "gpt-4.1-nano"),
    "anthropic": ("claude-sonnet-4-5", "claude-haiku-4-5"),
    "ollama": ("qwen2.5vl:7b", "qwen2.5vl:3b"),
    "mock": ("mock-planner", "mock-fast"),
}

KEY_ENV_VARS: dict[str, tuple[str, ...]] = {
    "openai": ("OPENAI_API_KEY", "SAYCLICK_API_KEY"),
    "anthropic": ("ANTHROPIC_API_KEY", "SAYCLICK_API_KEY"),
    "ollama": ("OLLAMA_API_KEY", "SAYCLICK_API_KEY"),
    "mock": (),
}

SECTION_KEYS: dict[str, set[str]] = {
    "model": {
        "backend",
        "planner",
        "fast",
        "base_url",
        "openai_base_url",
        "anthropic_base_url",
        "ollama_base_url",
    },
    "hotkeys": {"kill_switch"},
    "capture": {"fps", "max_width", "jpeg_quality"},
    "agent": {
        "max_steps",
        "max_plan_steps",
        "micro_steps_per_plan_step",
        "dry_run",
        "settle_ms",
        "trace_dir",
        "request_timeout_s",
        "max_retries",
    },
}

SECTION_ATTRS: dict[str, dict[str, str]] = {
    "model": {
        "backend": "backend",
        "planner": "planner_model",
        "fast": "fast_model",
        "base_url": "base_url",
        "openai_base_url": "openai_base_url",
        "anthropic_base_url": "anthropic_base_url",
        "ollama_base_url": "ollama_base_url",
    },
    "hotkeys": {"kill_switch": "kill_switch"},
    "capture": {"fps": "fps", "max_width": "max_width", "jpeg_quality": "jpeg_quality"},
    "agent": {
        "max_steps": "max_steps",
        "max_plan_steps": "max_plan_steps",
        "micro_steps_per_plan_step": "micro_steps_per_plan_step",
        "dry_run": "dry_run",
        "settle_ms": "settle_ms",
        "trace_dir": "trace_dir",
        "request_timeout_s": "request_timeout_s",
        "max_retries": "max_retries",
    },
}

# Applied in order; later entries win when two env vars target the same field.
ENV_OVERRIDES: tuple[tuple[str, str, str], ...] = (
    ("SAYCLICK_BACKEND", "backend", "str"),
    ("SAYCLICK_PLANNER_MODEL", "planner_model", "str"),
    ("SAYCLICK_FAST_MODEL", "fast_model", "str"),
    ("SAYCLICK_BASE_URL", "base_url", "str"),
    ("SAYCLICK_API_BASE_URL", "base_url", "str"),
    ("SAYCLICK_OPENAI_BASE_URL", "openai_base_url", "str"),
    ("SAYCLICK_ANTHROPIC_BASE_URL", "anthropic_base_url", "str"),
    ("SAYCLICK_OLLAMA_BASE_URL", "ollama_base_url", "str"),
    ("SAYCLICK_FPS", "fps", "float"),
    ("SAYCLICK_MAX_WIDTH", "max_width", "int"),
    ("SAYCLICK_JPEG_QUALITY", "jpeg_quality", "int"),
    ("SAYCLICK_KILL_SWITCH", "kill_switch", "str"),
    ("SAYCLICK_MAX_STEPS", "max_steps", "int"),
    ("SAYCLICK_MAX_PLAN_STEPS", "max_plan_steps", "int"),
    ("SAYCLICK_MICRO_STEPS_PER_PLAN_STEP", "micro_steps_per_plan_step", "int"),
    ("SAYCLICK_DRY_RUN", "dry_run", "bool"),
    ("SAYCLICK_SETTLE_MS", "settle_ms", "int"),
    ("SAYCLICK_TRACE_DIR", "trace_dir", "str"),
    ("SAYCLICK_REQUEST_TIMEOUT_S", "request_timeout_s", "float"),
    ("SAYCLICK_MAX_RETRIES", "max_retries", "int"),
)


@dataclass
class Config:
    """Runtime configuration for sayclick.

    ``planner_model``, ``fast_model`` and ``base_url`` are optional explicit
    overrides; when unset, backend-specific defaults are used.
    """

    backend: str = "mock"
    planner_model: Optional[str] = None
    fast_model: Optional[str] = None
    base_url: Optional[str] = None
    openai_base_url: str = DEFAULT_BASE_URLS["openai"]
    anthropic_base_url: str = DEFAULT_BASE_URLS["anthropic"]
    ollama_base_url: str = DEFAULT_BASE_URLS["ollama"]
    api_key: Optional[str] = field(default=None, repr=False, compare=False)
    api_key_source: Optional[str] = field(default=None, repr=False, compare=False)
    fps: float = 2.0
    max_width: int = 1280
    jpeg_quality: int = 70
    kill_switch: str = "esc"
    max_steps: int = 12
    max_plan_steps: int = 8
    micro_steps_per_plan_step: int = 3
    dry_run: bool = True
    settle_ms: int = 250
    trace_dir: str = "traces"
    request_timeout_s: float = 30.0
    max_retries: int = 2
    config_path: Optional[str] = None

    def base_url_for(self, backend: Optional[str] = None) -> str:
        name = validate_backend(self.backend if backend is None else backend)
        if self.base_url:
            return self.base_url.strip().rstrip("/")
        urls = {
            "openai": self.openai_base_url,
            "anthropic": self.anthropic_base_url,
            "ollama": self.ollama_base_url,
        }
        return str(urls.get(name, "")).strip().rstrip("/")

    def planner_model_for(self, backend: Optional[str] = None) -> str:
        name = validate_backend(self.backend if backend is None else backend)
        if self.planner_model:
            return self.planner_model
        return DEFAULT_MODELS[name][0]

    def fast_model_for(self, backend: Optional[str] = None) -> str:
        name = validate_backend(self.backend if backend is None else backend)
        if self.fast_model:
            return self.fast_model
        return DEFAULT_MODELS[name][1]

    def requires_api_key(self, backend: Optional[str] = None) -> bool:
        name = validate_backend(self.backend if backend is None else backend)
        if name == "openai":
            # Local OpenAI-compatible servers (LM Studio, vLLM, ...) need no key.
            return not is_loopback_url(self.base_url_for(name))
        # The Anthropic adapter validates that a non-empty key is always present
        # (use a placeholder value when pointing it at a proxy that ignores auth).
        return name == "anthropic"

    def with_backend(self, backend: str, env: Optional[Mapping[str, str]] = None) -> "Config":
        """Return a copy configured for ``backend`` with credentials re-resolved."""

        name = validate_backend(backend)
        env_map: Mapping[str, str] = os.environ if env is None else env
        key, source = resolve_api_key(name, env_map)
        return replace(self, backend=name, api_key=key, api_key_source=source)


def validate_backend(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"backend must be one of: {', '.join(SUPPORTED_BACKENDS)}")
    name = value.strip().lower()
    if name not in SUPPORTED_BACKENDS:
        raise ConfigError(
            f"unsupported backend {value!r}; choose one of: {', '.join(SUPPORTED_BACKENDS)}"
        )
    return name


def is_loopback_url(url: str) -> bool:
    if not isinstance(url, str) or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        return False
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() not in ("http", "https"):
            return False
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except ValueError:
        return False
    if not host or (port is not None and not 1 <= port <= 65535):
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return True
    if host == "0.0.0.0":
        # Unspecified IPv4 address: commonly used for local-only model servers.
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def resolve_api_key(backend: str, env: Mapping[str, str]) -> tuple[Optional[str], Optional[str]]:
    """Return ``(api_key, source_env_var)`` for the active backend."""

    for var in KEY_ENV_VARS.get(backend, ()):
        value = env.get(var)
        if not isinstance(value, str) or not value.strip():
            continue
        if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in value):
            # Never echo the value: it may be a real credential.
            raise ConfigError(
                f"API key from {var} contains invalid characters; "
                "use a printable ASCII key without control characters"
            )
        return value.strip(), var
    return None, None


def missing_key_hint(backend: str) -> str:
    names = KEY_ENV_VARS.get(backend, ())
    joined = " or ".join(names) if names else "the provider's API key environment variable"
    return (
        f"Missing API key for backend '{backend}'. Set {joined}, "
        "or use --backend mock for a key-free dry-run demo."
    )


def _validate_url(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be a non-empty http(s) URL")
    url = value.strip()
    # Reject raw control characters before urlsplit silently strips some of them.
    if any(ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F for ch in url):
        raise ConfigError(f"{label} must not contain control characters")
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise ConfigError(f"{label} is not a valid URL: {value!r}") from exc
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ConfigError(f"{label} must be an http(s) URL, got {value!r}")
    if any(ch.isspace() for ch in url):
        raise ConfigError(f"{label} must not contain whitespace")
    try:
        host = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise ConfigError(f"{label} has an invalid host or port: {exc}") from exc
    if not host:
        raise ConfigError(f"{label} must include a host")
    if port is not None and not 1 <= port <= 65535:
        raise ConfigError(f"{label} port must be between 1 and 65535")
    return url.rstrip("/")


def _require_number(cfg: Config, attr: str, low: float, high: float) -> None:
    value = getattr(cfg, attr)
    label = attr.replace("_", " ")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ConfigError(f"{label} must be a finite number, got {value!r}")
    number = float(value)
    if not low <= number <= high:
        raise ConfigError(f"{label} must be between {low:g} and {high:g}, got {value!r}")
    setattr(cfg, attr, number)


def _require_int(cfg: Config, attr: str, low: int, high: int) -> None:
    value = getattr(cfg, attr)
    label = attr.replace("_", " ")
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{label} must be an integer, got {value!r}")
    if not low <= value <= high:
        raise ConfigError(f"{label} must be between {low} and {high}, got {value!r}")


def _require_bool(cfg: Config, attr: str) -> None:
    value = getattr(cfg, attr)
    if not isinstance(value, bool):
        raise ConfigError(f"{attr} must be true or false, got {value!r}")


def _validate_config(cfg: Config) -> None:
    cfg.backend = validate_backend(cfg.backend)

    for attr in ("planner_model", "fast_model", "base_url"):
        value = getattr(cfg, attr)
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ConfigError(f"{attr} must be a non-empty string when set")
            setattr(cfg, attr, value.strip())

    cfg.openai_base_url = _validate_url(cfg.openai_base_url, "openai_base_url")
    cfg.anthropic_base_url = _validate_url(cfg.anthropic_base_url, "anthropic_base_url")
    cfg.ollama_base_url = _validate_url(cfg.ollama_base_url, "ollama_base_url")
    if cfg.base_url is not None:
        cfg.base_url = _validate_url(cfg.base_url, "base_url")

    try:
        cfg.kill_switch = normalize_kill_key(cfg.kill_switch)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc

    if not isinstance(cfg.trace_dir, str) or not cfg.trace_dir.strip():
        raise ConfigError("trace_dir must be a non-empty path string")
    cfg.trace_dir = cfg.trace_dir.strip()

    _require_bool(cfg, "dry_run")
    _require_number(cfg, "fps", 0.1, 30.0)
    _require_int(cfg, "max_width", 160, 7680)
    _require_int(cfg, "jpeg_quality", 1, 95)
    _require_int(cfg, "max_steps", 1, 200)
    _require_int(cfg, "max_plan_steps", 1, 30)
    _require_int(cfg, "micro_steps_per_plan_step", 1, 10)
    _require_int(cfg, "settle_ms", 0, 10000)
    _require_int(cfg, "max_retries", 0, 5)
    _require_number(cfg, "request_timeout_s", 1.0, 300.0)


# ---------------------------------------------------------------------------
# TOML loading (tomllib on 3.11+, tomli if installed, else bundled fallback)
# ---------------------------------------------------------------------------


def _strip_toml_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for index, ch in enumerate(line):
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch == "#":
                return line[:index]
    return line


def _split_inline_items(inner: str, source: str, lineno: int) -> list[str]:
    items: list[str] = []
    current: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for ch in inner:
        if in_double:
            current.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            current.append(ch)
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
            current.append(ch)
        elif ch == "'":
            in_single = True
            current.append(ch)
        elif ch == "[":
            depth += 1
            current.append(ch)
        elif ch == "]":
            depth -= 1
            if depth < 0:
                raise ConfigError(f"{source}:{lineno}: unexpected ']' in array")
            current.append(ch)
        elif ch == "," and depth == 0:
            items.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if in_single or in_double:
        raise ConfigError(f"{source}:{lineno}: unterminated string in array")
    tail = "".join(current).strip()
    if tail:
        items.append(tail)
    return items


# TOML numbers: underscores only between digits, and no leading zeros in the
# integer part (0, +0, -0, 0.5 and 0e0 are fine). The looser shape patterns let
# malformed literals raise a specific "invalid ... literal" error instead of
# the generic unsupported-value message.
_INT_RE = re.compile(r"^[+-]?(?:0|[1-9](?:_?[0-9])*)$")
_INT_SHAPE_RE = re.compile(r"^[+-]?[0-9][0-9_]*$")
_FLOAT_RE = re.compile(
    r"^[+-]?(?:0|[1-9](?:_?[0-9])*)"
    r"(?:\.[0-9](?:_?[0-9])*)?"
    r"(?:[eE][+-]?[0-9](?:_?[0-9])*)?$"
)
_FLOAT_SHAPE_RE = re.compile(r"^[+-]?[0-9][0-9_]*(?:\.[0-9_]*)?(?:[eE][+-]?[0-9_]*)?$")


_TOML_STRING_ESCAPES: dict[str, str] = {
    "b": "\b",
    "t": "\t",
    "n": "\n",
    "f": "\f",
    "r": "\r",
    '"': '"',
    "\\": "\\",
}
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _parse_toml_basic_string(value: str, source: str, lineno: int) -> str:
    """Decode a TOML basic string using TOML escapes instead of JSON's.

    JSON and TOML disagree on several escapes: TOML accepts ``\\UXXXXXXXX`` and
    raw tabs inside strings but rejects ``\\/``, and surrogate escapes are not
    valid scalar values. Reusing ``json.loads`` here silently accepted ``\\/``
    and rejected valid strings.
    """

    out: list[str] = []
    index = 1
    length = len(value)
    while index < length:
        char = value[index]
        if char == '"':
            if index != length - 1:
                raise ConfigError(
                    f"{source}:{lineno}: invalid string (unexpected text after closing quote)"
                )
            return "".join(out)
        if char != "\\":
            code = ord(char)
            if (code < 0x20 and char != "\t") or code == 0x7F:
                raise ConfigError(
                    f"{source}:{lineno}: invalid string (control character must be escaped)"
                )
            out.append(char)
            index += 1
            continue
        index += 1
        if index >= length:
            raise ConfigError(f"{source}:{lineno}: invalid string (unterminated escape)")
        escape = value[index]
        if escape in _TOML_STRING_ESCAPES:
            out.append(_TOML_STRING_ESCAPES[escape])
            index += 1
            continue
        if escape in ("u", "U"):
            width = 4 if escape == "u" else 8
            digits = value[index + 1 : index + 1 + width]
            if len(digits) != width or any(ch not in _HEX_DIGITS for ch in digits):
                raise ConfigError(f"{source}:{lineno}: invalid string (invalid \\{escape} escape)")
            code = int(digits, 16)
            if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                raise ConfigError(
                    f"{source}:{lineno}: invalid string (\\{escape} escape is not a Unicode scalar value)"
                )
            out.append(chr(code))
            index += 1 + width
            continue
        raise ConfigError(f"{source}:{lineno}: invalid string (unknown escape \\{escape})")
    raise ConfigError(f"{source}:{lineno}: invalid string (unterminated string)")


def _parse_toml_scalar(raw: str, source: str, lineno: int, _depth: int = 0) -> Any:
    value = raw.strip()
    if not value:
        raise ConfigError(f"{source}:{lineno}: missing value")
    if _depth > 32:
        raise ConfigError(f"{source}:{lineno}: array values are nested too deeply")
    if value.startswith('"'):
        return _parse_toml_basic_string(value, source, lineno)
    if value.startswith("'"):
        if len(value) < 2 or not value.endswith("'") or "'" in value[1:-1]:
            raise ConfigError(f"{source}:{lineno}: invalid literal string")
        for char in value[1:-1]:
            code = ord(char)
            # Literal strings keep backslashes verbatim, but TOML still forbids
            # raw control characters here (tab is the only allowed exception).
            if (code < 0x20 and char != "\t") or code == 0x7F:
                raise ConfigError(
                    f"{source}:{lineno}: invalid string (control character must be escaped)"
                )
        return value[1:-1]
    if value.startswith("["):
        if not value.endswith("]"):
            if _array_closes_before_end(value):
                raise ConfigError(f"{source}:{lineno}: unexpected text after array: {value!r}")
            raise ConfigError(f"{source}:{lineno}: unterminated array")
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [
            _parse_toml_scalar(item, source, lineno, _depth + 1)
            for item in _split_inline_items(inner, source, lineno)
        ]
    if value in ("true", "false"):
        return value == "true"
    if _INT_SHAPE_RE.match(value):
        if not _INT_RE.match(value):
            raise ConfigError(f"{source}:{lineno}: invalid integer literal {value!r}")
        try:
            return int(value.replace("_", ""))
        except ValueError as exc:
            raise ConfigError(f"{source}:{lineno}: invalid or too-large integer literal") from exc
    if _FLOAT_SHAPE_RE.match(value) and any(ch in value for ch in ".eE"):
        if not _FLOAT_RE.match(value):
            raise ConfigError(f"{source}:{lineno}: invalid float literal {value!r}")
        try:
            number = float(value.replace("_", ""))
        except ValueError as exc:
            raise ConfigError(f"{source}:{lineno}: invalid float literal {value!r}") from exc
        if not math.isfinite(number):
            raise ConfigError(f"{source}:{lineno}: float must be finite")
        return number
    raise ConfigError(f"{source}:{lineno}: unsupported TOML value {value!r}")


def _toml_array_state(text: str) -> tuple[int, bool]:
    """Return ``(bracket depth, inside a quoted string)`` for an array value.

    Used to tell whether an array that starts on one line closes on it. Quotes
    and escapes are skipped so brackets inside strings or comments do not count.
    """

    depth = 0
    in_single = False
    in_double = False
    escaped = False
    for ch in text:
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        elif ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
    return depth, in_single or in_double


def _array_closes_before_end(value: str) -> bool:
    """True when an array value closes and non-blank text follows the ``]``.

    Mirrors ``_toml_array_state``: brackets inside quoted strings are ignored.
    Lets the parser report trailing junk as such instead of calling it an
    unterminated array.
    """

    depth = 0
    in_single = False
    in_double = False
    escaped = False
    for index, ch in enumerate(value):
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        elif ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return bool(value[index + 1 :].strip())
    return False


def fallback_parse_toml(text: str, source: str = "<config>") -> dict[str, Any]:
    """Small TOML subset parser used only when tomllib/tomli are unavailable.

    Supports ``[section]`` tables, bare keys, basic/literal strings, booleans,
    integers, floats, and arrays of those scalar values -- everything
    sayclick's config schema uses. Arrays may span several lines, as TOML
    allows, with comments and a trailing comma before the closing bracket.
    """

    data: dict[str, Any] = {}
    seen_tables: set[str] = set()
    current: dict[str, Any] = data
    current_name: Optional[str] = None
    lines = text.splitlines()
    index = 0

    while index < len(lines):
        lineno = index + 1
        raw_line = lines[index]
        index += 1
        if lineno == 1 and raw_line.startswith("\ufeff"):
            raw_line = raw_line[1:]
        line = _strip_toml_comment(raw_line).strip()
        if not line:
            continue
        if line.startswith("["):
            if not line.endswith("]") or line.startswith("[["):
                raise ConfigError(f"{source}:{lineno}: invalid table header")
            name = line[1:-1].strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
                raise ConfigError(f"{source}:{lineno}: invalid table name {name!r}")
            if name in seen_tables:
                raise ConfigError(f"{source}:{lineno}: duplicate table [{name}]")
            seen_tables.add(name)
            current_name = name
            table: dict[str, Any] = {}
            data[name] = table
            current = table
            continue
        if "=" not in line:
            raise ConfigError(f"{source}:{lineno}: expected 'key = value'")
        raw_key, raw_value = line.split("=", 1)
        key = raw_key.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ConfigError(f"{source}:{lineno}: invalid key {key!r}")
        if key in current:
            location = f"[{current_name}]." if current_name else ""
            raise ConfigError(f"{source}:{lineno}: duplicate key {location}{key}")
        if raw_value.lstrip().startswith("["):
            depth, in_string = _toml_array_state(raw_value)
            if in_string:
                raise ConfigError(f"{source}:{lineno}: invalid string (unterminated string)")
            while depth > 0:
                if index >= len(lines):
                    raise ConfigError(f"{source}:{lineno}: unterminated array")
                more = _strip_toml_comment(lines[index]).strip()
                index += 1
                if not more:
                    continue
                raw_value = raw_value.rstrip() + " " + more
                depth, in_string = _toml_array_state(raw_value)
                if in_string:
                    raise ConfigError(f"{source}:{lineno}: invalid string (unterminated string)")
        current[key] = _parse_toml_scalar(raw_value, source, lineno)

    return data


def parse_toml_text(
    text: str, source: str = "<config>", *, force_fallback: bool = False
) -> dict[str, Any]:
    """Parse TOML using the best available parser."""

    if not force_fallback:
        try:
            import tomllib  # type: ignore[import-not-found]
        except ImportError:
            try:
                import tomli as tomllib  # type: ignore[no-redef]
            except ImportError:
                tomllib = None  # type: ignore[assignment]
        if tomllib is not None:
            try:
                return tomllib.loads(text)
            except Exception as exc:  # TOMLDecodeError subclasses ValueError
                raise ConfigError(f"Invalid TOML in {source}: {exc}") from exc
    return fallback_parse_toml(text, source)


def _apply_toml(cfg: Config, data: Mapping[str, Any], source: str) -> None:
    allowed_sections = ", ".join(f"[{name}]" for name in SECTION_KEYS)
    for key, value in data.items():
        if not isinstance(value, Mapping):
            raise ConfigError(
                f"Unknown top-level key {key!r} in {source}; "
                f"settings must live under one of: {allowed_sections}"
            )
        if key not in SECTION_KEYS:
            raise ConfigError(
                f"Unknown config section [{key}] in {source}; allowed sections: {allowed_sections}"
            )
        for subkey, subvalue in value.items():
            if subkey not in SECTION_KEYS[key]:
                allowed_keys = ", ".join(sorted(SECTION_KEYS[key]))
                raise ConfigError(
                    f"Unknown config key [{key}].{subkey} in {source}; allowed keys: {allowed_keys}"
                )
            attr = SECTION_ATTRS[key][subkey]
            setattr(cfg, attr, subvalue)


def _parse_env_bool(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"Environment variable {name} must be a boolean (true/false), got {raw!r}")


def _apply_env(cfg: Config, env: Mapping[str, str]) -> None:
    for var, attr, kind in ENV_OVERRIDES:
        if var not in env:
            continue
        raw = env[var]
        if not isinstance(raw, str):
            raise ConfigError(f"Environment variable {var} must be a string")
        if kind == "str":
            value: Any = raw.strip()
        elif kind == "bool":
            value = _parse_env_bool(var, raw)
        elif kind == "int":
            text = raw.strip()
            try:
                # Underscores are allowed only between digits ("1_000"), the
                # same rule the bundled TOML parser applies. The old pattern
                # accepted trailing or doubled underscores ("3_", "1__0").
                if not re.fullmatch(r"[+-]?[0-9]+(?:_[0-9]+)*", text):
                    raise ValueError
                value = int(text.replace("_", ""))
            except ValueError as exc:
                raise ConfigError(f"Environment variable {var} must be an integer, got {raw!r}") from exc
        elif kind == "float":
            text = raw.strip()
            try:
                value = float(text)
            except ValueError as exc:
                raise ConfigError(f"Environment variable {var} must be a number, got {raw!r}") from exc
            if not math.isfinite(value):
                raise ConfigError(f"Environment variable {var} must be finite, got {raw!r}")
        else:  # pragma: no cover - internal guard
            raise ConfigError(f"Unknown env override kind {kind!r}")
        setattr(cfg, attr, value)


def find_config_path(
    explicit: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[str] = None,
) -> Optional[Path]:
    env_map: Mapping[str, str] = os.environ if env is None else env
    if explicit is not None and str(explicit).strip():
        candidate = Path(str(explicit)).expanduser()
        if not candidate.is_file():
            raise ConfigError(f"Config file not found: {candidate}")
        return candidate
    env_path = env_map.get("SAYCLICK_CONFIG")
    if isinstance(env_path, str) and env_path.strip():
        candidate = Path(env_path.strip()).expanduser()
        if not candidate.is_file():
            raise ConfigError(f"Config file from SAYCLICK_CONFIG not found: {candidate}")
        return candidate
    base = Path(cwd) if cwd is not None else Path.cwd()
    candidate = base / "sayclick.toml"
    if candidate.is_file():
        return candidate
    return None


def load_config(
    path: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[str] = None,
) -> Config:
    """Load configuration with precedence: defaults < TOML < env."""

    env_map: Mapping[str, str] = dict(os.environ) if env is None else env
    cfg = Config()

    config_path = find_config_path(path, env_map, cwd)
    if config_path is not None:
        try:
            text = config_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise ConfigError(f"Could not read config file {config_path}: {exc}") from exc
        data = parse_toml_text(text, str(config_path))
        _apply_toml(cfg, data, str(config_path))
        cfg.config_path = str(config_path)

    _apply_env(cfg, env_map)
    _validate_config(cfg)
    cfg.api_key, cfg.api_key_source = resolve_api_key(cfg.backend, env_map)
    return cfg
