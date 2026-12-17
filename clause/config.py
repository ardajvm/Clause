"""Layered configuration management for Clause (TOML + Project + Profiles + Env + CLI)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_ROUTER = "groq"
DEFAULT_COMPILER = "gcc"
DEFAULT_OPTIMIZATION = "-O2"
DEFAULT_MAX_RETRIES = 2
DEFAULT_TIMEOUT = 120
DEFAULT_TEMPERATURE = 0.0
PROJECT_CONFIG_FILENAME = ".clause.toml"

BUILTIN_ROUTER_DEFAULTS: dict[str, dict[str, str]] = {
    "groq": {
        "model": "openai/gpt-oss-120b",
        "sidecar_model": "openai/gpt-oss-20b",
        "env_var": "GROQ_API_KEY",
    },
    "openrouter": {
        "model": "anthropic/claude-sonnet-4",
        "sidecar_model": "google/gemini-2.5-flash",
        "env_var": "OPENROUTER_API_KEY",
    },
}


class ConfigError(Exception):
    """Raised when configuration loading, parsing, or updating fails."""


@dataclass(frozen=True)
class ResolvedConfig:
    """Effective runtime configuration after layered precedence resolution."""

    router: str
    compiler: str
    model: str
    sidecar_model: str
    api_key: str | None
    optimization: str
    max_retries: int
    timeout: int | None
    temperature: float
    effort: str | None
    config_path: Path
    project_config_path: Path | None


def get_config_path(explicit_path: str | None = None) -> Path:
    """Return the global config file path from explicit arg, CLAUSE_CONFIG, or default."""
    if explicit_path:
        return Path(explicit_path).expanduser()
    env_path = os.environ.get("CLAUSE_CONFIG")
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / ".config" / "clause" / "config.toml"


def find_project_config(start_dir: Path | None = None) -> Path | None:
    """Search current and parent directories for a project-local .clause.toml."""
    current = (start_dir or Path.cwd()).resolve()
    for directory in (current, *current.parents):
        candidate = directory / PROJECT_CONFIG_FILENAME
        if candidate.is_file():
            return candidate
    return None


def default_config_dict() -> dict[str, Any]:
    """Return the initial config.toml structure."""
    return {
        "default_router": DEFAULT_ROUTER,
        "default_compiler": DEFAULT_COMPILER,
        "optimization": DEFAULT_OPTIMIZATION,
        "max_retries": DEFAULT_MAX_RETRIES,
        "timeout": DEFAULT_TIMEOUT,
        "temperature": DEFAULT_TEMPERATURE,
        "routers": {
            "groq": {
                "api_key": "",
                "model": BUILTIN_ROUTER_DEFAULTS["groq"]["model"],
                "sidecar_model": BUILTIN_ROUTER_DEFAULTS["groq"]["sidecar_model"],
            },
            "openrouter": {
                "api_key": "",
                "model": BUILTIN_ROUTER_DEFAULTS["openrouter"]["model"],
                "sidecar_model": BUILTIN_ROUTER_DEFAULTS["openrouter"]["sidecar_model"],
            },
        },
    }


def _format_toml_value(value: Any) -> str:
    """Serialize a primitive Python value to a TOML literal."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def dump_toml(data: dict[str, Any]) -> str:
    """Serialize a nested config dict into clean TOML text."""
    lines: list[str] = []
    scalars: list[tuple[str, Any]] = []
    tables: list[tuple[str, dict[str, Any]]] = []

    for key, val in data.items():
        if isinstance(val, dict):
            tables.append((key, val))
        else:
            scalars.append((key, val))

    for key, val in scalars:
        lines.append(f"{key} = {_format_toml_value(val)}")

    for table_name, table_data in tables:
        if lines:
            lines.append("")
        _write_toml_table(lines, table_name, table_data)

    return "\n".join(lines) + "\n"


def _write_toml_table(lines: list[str], prefix: str, table: dict[str, Any]) -> None:
    """Recursively emit TOML table sections."""
    subtables: list[tuple[str, dict[str, Any]]] = []
    entries: list[tuple[str, Any]] = []

    for key, val in table.items():
        if isinstance(val, dict):
            subtables.append((f"{prefix}.{key}", val))
        else:
            entries.append((key, val))

    if entries or not subtables:
        lines.append(f"[{prefix}]")
        for key, val in entries:
            lines.append(f"{key} = {_format_toml_value(val)}")

    for sub_prefix, sub_data in subtables:
        if lines and lines[-1] != "":
            lines.append("")
        _write_toml_table(lines, sub_prefix, sub_data)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge two config dictionaries (override wins)."""
    merged = dict(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def mask_secret(value: str) -> str:
    """Mask an API key for safe display."""
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def redact_config_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of config data with any api_key fields masked."""
    redacted: dict[str, Any] = {}
    for key, val in data.items():
        if isinstance(val, dict):
            redacted[key] = redact_config_dict(val)
        elif key == "api_key" and isinstance(val, str) and val:
            redacted[key] = mask_secret(val)
        else:
            redacted[key] = val
    return redacted


def load_raw_config(path: Path) -> dict[str, Any]:
    """Load config.toml if it exists, otherwise return empty dict."""
    if not path.exists():
        return {}
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"Failed to read config '{path}': {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"Invalid config root in '{path}'.")
    return data


def save_raw_config(path: Path, data: dict[str, Any]) -> None:
    """Write config dictionary to TOML file with UTF-8 encoding."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(dump_toml(data))


def init_config(path: Path, force: bool = False) -> Path:
    """Create a default config.toml file."""
    if path.exists() and not force:
        raise ConfigError(f"Config already exists at '{path}'. Use --force to overwrite.")
    save_raw_config(path, default_config_dict())
    return path


def _parse_typed_value(raw: str) -> Any:
    """Convert CLI string values to bool/int/float when appropriate."""
    lower = raw.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def get_config_value(path: Path, dotted_key: str) -> Any:
    """Read a dotted key from config.toml."""
    if not dotted_key or any(not part for part in dotted_key.split(".")):
        raise ConfigError(f"Invalid config key: '{dotted_key}'")
    data = load_raw_config(path)
    cursor: Any = data
    for part in dotted_key.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            raise ConfigError(f"Key '{dotted_key}' not found in '{path}'.")
        cursor = cursor[part]
    return cursor


def set_config_value(path: Path, dotted_key: str, raw_value: str) -> None:
    """Set a dotted key (e.g. 'routers.groq.api_key') in config.toml."""
    if not dotted_key or any(not part for part in dotted_key.split(".")):
        raise ConfigError(f"Invalid config key: '{dotted_key}'")

    data = load_raw_config(path) if path.exists() else default_config_dict()
    parts = dotted_key.split(".")
    cursor: dict[str, Any] = data

    for part in parts[:-1]:
        existing = cursor.get(part)
        if existing is None:
            cursor[part] = {}
            existing = cursor[part]
        elif not isinstance(existing, dict):
            raise ConfigError(f"Cannot descend into non-table key '{part}'.")
        cursor = existing

    cursor[parts[-1]] = _parse_typed_value(raw_value)
    save_raw_config(path, data)


def unset_config_value(path: Path, dotted_key: str) -> bool:
    """Remove a dotted key from config.toml. Returns True if removed."""
    if not dotted_key or any(not part for part in dotted_key.split(".")):
        raise ConfigError(f"Invalid config key: '{dotted_key}'")
    if not path.exists():
        return False
    data = load_raw_config(path)
    parts = dotted_key.split(".")
    cursor: Any = data
    for part in parts[:-1]:
        if not isinstance(cursor, dict) or part not in cursor:
            return False
        cursor = cursor[part]
    if not isinstance(cursor, dict) or parts[-1] not in cursor:
        return False
    del cursor[parts[-1]]
    save_raw_config(path, data)
    return True


def resolve_runtime_config(
    *,
    config_path: str | None = None,
    profile: str | None = None,
    router: str | None = None,
    compiler: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    optimization: str | None = None,
    max_retries: int | None = None,
    timeout: int | None = None,
    temperature: float | None = None,
    effort: str | None = None,
) -> ResolvedConfig:
    """Resolve config: CLI > Env > Profile > Project (.clause.toml) > Global > Defaults."""
    global_path = get_config_path(config_path)
    raw = load_raw_config(global_path)

    project_path = None if config_path else find_project_config()
    if project_path is not None and project_path.resolve() != global_path.resolve():
        raw = _deep_merge(raw, load_raw_config(project_path))

    profile_name = profile or os.environ.get("CLAUSE_PROFILE") or raw.get("default_profile")
    profile_section: dict[str, Any] = {}
    if profile_name:
        profiles_table = raw.get("profiles") if isinstance(raw.get("profiles"), dict) else {}
        candidate = profiles_table.get(profile_name)
        if isinstance(candidate, dict):
            profile_section = candidate
        elif profile:
            raise ConfigError(f"Profile '{profile_name}' not found in config.")

    effective_router = (
        router
        or os.environ.get("CLAUSE_ROUTER")
        or profile_section.get("router")
        or raw.get("default_router")
        or DEFAULT_ROUTER
    )
    effective_compiler = (
        compiler
        or os.environ.get("CLAUSE_COMPILER")
        or profile_section.get("compiler")
        or raw.get("default_compiler")
        or DEFAULT_COMPILER
    )

    routers_table = raw.get("routers") if isinstance(raw.get("routers"), dict) else {}
    router_section = (
        routers_table.get(effective_router)
        if isinstance(routers_table.get(effective_router), dict)
        else {}
    )
    builtin = BUILTIN_ROUTER_DEFAULTS.get(effective_router, {})

    effective_model = (
        model
        or os.environ.get("CLAUSE_MODEL")
        or profile_section.get("model")
        or router_section.get("model")
        or builtin.get("model")
        or ""
    )
    effective_sidecar = (
        profile_section.get("sidecar_model")
        or router_section.get("sidecar_model")
        or builtin.get("sidecar_model")
        or effective_model
    )

    router_env_var = builtin.get("env_var", "")
    effective_api_key = (
        api_key
        or os.environ.get("CLAUSE_API_KEY")
        or (os.environ.get(router_env_var) if router_env_var else None)
        or (profile_section.get("api_key") or None)
        or (router_section.get("api_key") or None)
    )

    effective_opt = (
        optimization
        or profile_section.get("optimization")
        or raw.get("optimization")
        or DEFAULT_OPTIMIZATION
    )
    effective_retries = (
        max_retries
        if max_retries is not None
        else int(profile_section.get("max_retries", raw.get("max_retries", DEFAULT_MAX_RETRIES)))
    )
    effective_timeout = (
        timeout
        if timeout is not None
        else profile_section.get("timeout", raw.get("timeout", DEFAULT_TIMEOUT))
    )
    effective_temperature = float(
        temperature
        if temperature is not None
        else profile_section.get("temperature", raw.get("temperature", DEFAULT_TEMPERATURE))
    )
    effective_effort = (
        effort
        or os.environ.get("CLAUSE_EFFORT")
        or profile_section.get("effort")
        or raw.get("effort")
    )

    return ResolvedConfig(
        router=effective_router,
        compiler=effective_compiler,
        model=effective_model,
        sidecar_model=effective_sidecar,
        api_key=effective_api_key,
        optimization=effective_opt,
        max_retries=effective_retries,
        timeout=effective_timeout,
        temperature=effective_temperature,
        effort=effective_effort,
        config_path=global_path,
        project_config_path=project_path,
    )
