"""CLI entry point for Clause."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile

from clause import __version__
from clause.compilers import get_compiler, list_compilers
from clause.config import (
    ConfigError,
    dump_toml,
    find_project_config,
    get_config_path,
    get_config_value,
    init_config,
    load_raw_config,
    mask_secret,
    redact_config_dict,
    resolve_runtime_config,
    set_config_value,
    unset_config_value,
)
from clause.pipeline import compile_program, emit_program
from clause.providers import ProviderError, get_provider, list_providers


def _add_router_args(parser: argparse.ArgumentParser) -> None:
    """Add router/model/config override flags."""
    parser.add_argument(
        "-r",
        "--router",
        choices=list_providers(),
        default=None,
        help="AI router provider (overrides config/env)",
    )
    parser.add_argument(
        "-m",
        "--model",
        default=None,
        help="Model identifier for the selected router",
    )
    parser.add_argument(
        "-k",
        "--api-key",
        default=None,
        help="API key for the selected router (overrides config/env)",
    )
    parser.add_argument(
        "-p",
        "--profile",
        default=None,
        help="Named [profiles.<name>] preset from config",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to a custom config.toml file",
    )
    parser.add_argument(
        "-t",
        "--timeout",
        type=int,
        default=None,
        help="HTTP request timeout in seconds",
    )


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    """Add source and runtime override flags shared by build/run/emit."""
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("source", nargs="?", help="Clause source file")
    source.add_argument("-c", "--text", help="Inline natural language program text")

    parser.add_argument(
        "-C",
        "--compiler",
        choices=list_compilers(),
        default=None,
        help="Target compiler backend (overrides config/env)",
    )
    _add_router_args(parser)
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Sampling temperature (default: 0.0)",
    )
    parser.add_argument(
        "-e",
        "--effort",
        choices=["low", "medium", "high"],
        default=None,
        help="Reasoning effort level (for models that support reasoning_effort)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show generated intermediate code and router calls",
    )


def _add_narration_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--narrate",
        action="store_true",
        help="Generate live stage names and commentary using the sidecar model",
    )


def _build_runtime_config(args: argparse.Namespace, *, optimization: str | None = None):
    return resolve_runtime_config(
        config_path=args.config,
        profile=getattr(args, "profile", None),
        router=args.router,
        compiler=getattr(args, "compiler", None),
        model=args.model,
        api_key=args.api_key,
        optimization=optimization,
        timeout=args.timeout,
        temperature=getattr(args, "temperature", None),
        effort=getattr(args, "effort", None),
    )


def cmd_build(args: argparse.Namespace) -> int:
    """Compile a Clause source file or inline text into a native binary."""
    try:
        cfg = _build_runtime_config(args, optimization="-O0" if args.debug else None)
        compile_program(
            cfg,
            source_path=args.source,
            source_text=args.text,
            output_path=args.output,
            emit_source=args.emit_source,
            verbose=args.verbose,
            narrate=args.narrate,
        )
        return 0
    except (FileNotFoundError, ValueError, ConfigError, ProviderError, RuntimeError) as e:
        print(f"\n  Error: {e}", file=sys.stderr)
        return 1


def cmd_run(args: argparse.Namespace) -> int:
    """Compile into a temporary directory and execute immediately."""
    with tempfile.TemporaryDirectory(prefix="clause_") as tmpdir:
        basename = os.path.splitext(os.path.basename(args.source))[0] if args.source else "program"
        binary_base = os.path.join(tmpdir, basename)
        try:
            cfg = _build_runtime_config(args)
            binary_path = compile_program(
                cfg,
                source_path=args.source,
                source_text=args.text,
                output_path=binary_base,
                verbose=args.verbose,
                narrate=args.narrate,
            )
        except (FileNotFoundError, ValueError, ConfigError, ProviderError, RuntimeError) as e:
            print(f"\n  Error: {e}", file=sys.stderr)
            return 1

        print(f"  {'─' * 40}", file=sys.stderr)
        print(f"  ▶ Running {os.path.basename(binary_path)}...\n", file=sys.stderr)
        result = subprocess.run([binary_path, *args.prog_args])
        return result.returncode


def cmd_emit(args: argparse.Namespace) -> int:
    """Print generated intermediate code (C11 or LLVM IR) to stdout."""
    try:
        cfg = _build_runtime_config(args)
        code = emit_program(
            cfg,
            source_path=args.source,
            source_text=args.text,
            verbose=args.verbose,
        )
        print(code)
        return 0
    except (FileNotFoundError, ValueError, ConfigError, ProviderError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_config(args: argparse.Namespace) -> int:
    """Manage Clause configuration file."""
    path = get_config_path(args.config)
    try:
        if args.config_action == "init":
            created = init_config(path, force=args.force)
            print(f"Initialized config at {created}")
            return 0

        if args.config_action == "path":
            project_path = find_project_config()
            print(f"global:  {path} ({'exists' if path.exists() else 'missing'})")
            print(f"project: {project_path if project_path else '<none>'}")
            return 0

        if args.config_action == "get":
            val = get_config_value(path, args.key)
            if "api_key" in args.key and isinstance(val, str) and not args.reveal:
                val = mask_secret(val)
            print(val)
            return 0

        if args.config_action == "set":
            set_config_value(path, args.key, args.value)
            print(f"Updated {args.key} in {path}")
            return 0

        if args.config_action == "unset":
            removed = unset_config_value(path, args.key)
            print(f"Removed {args.key} from {path}" if removed else f"Key '{args.key}' not found")
            return 0

        # show
        if path.exists():
            raw = load_raw_config(path)
            display_data = raw if args.reveal else redact_config_dict(raw)
            print(f"# Config file: {path}\n")
            print(dump_toml(display_data), end="")
        else:
            cfg = resolve_runtime_config(config_path=str(path))
            key_display = (
                cfg.api_key if (args.reveal and cfg.api_key) else mask_secret(cfg.api_key or "")
            )
            print(f"# No config file at {path} (showing effective defaults)\n")
            print(f"router      = {cfg.router}")
            print(f"compiler    = {cfg.compiler}")
            print(f"model       = {cfg.model}")
            print(f"temperature = {cfg.temperature}")
            print(f"api_key     = {key_display or '<unset>'}")
        return 0
    except ConfigError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_models(args: argparse.Namespace) -> int:
    """List available models from the selected AI router."""
    try:
        cfg = _build_runtime_config(args)
        provider = get_provider(
            cfg.router,
            api_key=cfg.api_key,
            model=cfg.model,
            timeout=cfg.timeout,
        )
        models = provider.list_models()
        print(f"Available models on {provider.name} ({len(models)}):")
        for model_id in models:
            marker = " *" if model_id == cfg.model else ""
            print(f"  {model_id}{marker}")
        return 0
    except (ConfigError, ProviderError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def cmd_doctor(args: argparse.Namespace) -> int:
    """Diagnose compiler toolchains, configuration files, and router readiness."""
    try:
        cfg = _build_runtime_config(args)
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 1

    print(f"Clause {__version__} Diagnostics\n")
    print("Compilers:")
    for name in list_compilers():
        compiler = get_compiler(name)
        located = compiler.locate_toolchain()
        status = f"OK ({located})" if located else "MISSING"
        active = " [default]" if name == cfg.compiler else ""
        print(f"  {name:<6} {status}{active}")

    print("\nConfiguration:")
    print(f"  global:  {cfg.config_path} ({'exists' if cfg.config_path.exists() else 'missing'})")
    print(f"  project: {cfg.project_config_path or '<none>'}")
    print(f"  router:  {cfg.router}")
    print(f"  model:   {cfg.model}")
    print(f"  api_key: {mask_secret(cfg.api_key) if cfg.api_key else '<unset>'}")
    return 0


def cmd_version(_args: argparse.Namespace) -> int:
    """Print version and exit."""
    print(f"clause {__version__}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="clause",
        description="Clause -- Natural language compiler targeting GCC and LLVM",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # build
    p_build = sub.add_parser("build", help="Compile source to a native binary")
    p_build.add_argument("-o", "--output", help="Output binary path")
    p_build.add_argument(
        "--emit-source",
        action="store_true",
        help="Save generated intermediate code (.c or .ll) alongside the binary",
    )
    p_build.add_argument(
        "--debug",
        action="store_true",
        help="Compile without optimization (-O0)",
    )
    _add_common_args(p_build)
    _add_narration_arg(p_build)

    # run
    p_run = sub.add_parser("run", help="Compile and execute immediately")
    _add_common_args(p_run)
    p_run.add_argument(
        "prog_args",
        nargs="*",
        metavar="ARG",
        help="Arguments passed to the compiled program (use -- before program flags)",
    )
    _add_narration_arg(p_run)

    # emit
    p_emit = sub.add_parser("emit", help="Print generated intermediate code to stdout")
    _add_common_args(p_emit)

    # config
    p_config = sub.add_parser("config", help="Inspect or update config.toml")
    p_config.add_argument("--config", default=None, help="Path to config.toml")
    config_sub = p_config.add_subparsers(dest="config_action", required=True)

    p_cfg_show = config_sub.add_parser("show", help="Show current configuration")
    p_cfg_show.add_argument("--reveal", action="store_true", help="Show unmasked API keys")

    p_cfg_init = config_sub.add_parser("init", help="Create a default config.toml")
    p_cfg_init.add_argument("--force", action="store_true", help="Overwrite existing config.toml")

    config_sub.add_parser("path", help="Show global and project config paths")

    p_cfg_get = config_sub.add_parser("get", help="Read a dotted key from config.toml")
    p_cfg_get.add_argument("key", help="Dotted key (e.g. default_compiler)")
    p_cfg_get.add_argument("--reveal", action="store_true", help="Show unmasked API key")

    p_cfg_set = config_sub.add_parser("set", help="Set a dotted key in config.toml")
    p_cfg_set.add_argument("key", help="Dotted key (e.g. default_compiler, routers.groq.api_key)")
    p_cfg_set.add_argument("value", help="Value to assign")

    p_cfg_unset = config_sub.add_parser("unset", help="Remove a dotted key from config.toml")
    p_cfg_unset.add_argument("key", help="Dotted key to remove")

    # models
    p_models = sub.add_parser("models", help="List available models from the active router")
    _add_router_args(p_models)

    # doctor
    p_doctor = sub.add_parser("doctor", help="Check compilers, config, and API readiness")
    _add_router_args(p_doctor)

    # version
    sub.add_parser("version", help="Print version")

    raw_argv = list(sys.argv[1:] if argv is None else argv)
    prog_args: list[str] = []
    if "--" in raw_argv:
        sep = raw_argv.index("--")
        prog_args = raw_argv[sep + 1 :]
        raw_argv = raw_argv[:sep]

    args = parser.parse_args(raw_argv)
    if args.command == "run":
        args.prog_args += prog_args

    dispatch = {
        "build": cmd_build,
        "run": cmd_run,
        "emit": cmd_emit,
        "config": cmd_config,
        "models": cmd_models,
        "doctor": cmd_doctor,
        "version": cmd_version,
    }
    return dispatch[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
