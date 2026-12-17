"""Main compilation pipeline tying AI routers to GCC/LLVM backends."""

from __future__ import annotations

import os
import sys
import time

from .compilers import CompileResult, get_compiler
from .config import ResolvedConfig
from .providers import BaseProvider, ProviderError, get_provider
from .status import LiveStatus

_BOLD = "\033[1m"
_DIM = "\033[2m"
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_RED = "\033[31m"
_CYAN = "\033[36m"
_RESET = "\033[0m"


def _status(icon: str, msg: str) -> None:
    print(f"  {icon} {msg}", file=sys.stderr)


def read_source(source_path: str | None, source_text: str | None = None) -> str:
    """Read and validate natural language input from a file or inline text."""
    if (source_path is None) == (source_text is None):
        raise ValueError("Provide either a source file or inline text with --text")
    if source_path is not None:
        if not os.path.isfile(source_path):
            raise FileNotFoundError(f"Source file not found: {source_path}")
        with open(source_path, encoding="utf-8") as f:
            source_text = f.read()
    if source_text is None or not source_text.strip():
        raise ValueError("Source file is empty" if source_path is not None else "Source text is empty")
    return source_text.strip()


def resolve_output_path(source_path: str | None, output_path: str | None) -> str:
    """Determine the target binary path, appending .exe on Windows if needed."""
    if output_path:
        target = output_path
    else:
        basename = os.path.splitext(os.path.basename(source_path))[0] if source_path else "program"
        parent = os.path.dirname(source_path or "") or "."
        target = os.path.join(parent, basename)
    if os.name == "nt" and not target.lower().endswith(".exe"):
        target += ".exe"
    return target


def _create_provider(config: ResolvedConfig) -> BaseProvider:
    return get_provider(
        config.router,
        api_key=config.api_key,
        model=config.model,
        sidecar_model=config.sidecar_model,
        timeout=config.timeout,
        temperature=config.temperature,
        effort=config.effort,
    )


def emit_program(
    config: ResolvedConfig,
    *,
    source_path: str | None = None,
    source_text: str | None = None,
    verbose: bool = False,
) -> str:
    """Generate intermediate code (C11 or LLVM IR) without compiling it."""
    text = read_source(source_path, source_text)
    compiler = get_compiler(config.compiler)
    prompts = compiler.get_prompts()
    provider = _create_provider(config)
    return provider.generate_code(text, prompts.system, verbose=verbose)


def compile_program(
    config: ResolvedConfig,
    *,
    source_path: str | None = None,
    source_text: str | None = None,
    output_path: str | None = None,
    emit_source: bool = False,
    verbose: bool = False,
    narrate: bool = False,
) -> str:
    """Full pipeline: input -> AI router -> GCC/LLVM backend -> native binary."""
    text = read_source(source_path, source_text)
    compiler = get_compiler(config.compiler)
    prompts = compiler.get_prompts()
    provider = _create_provider(config)

    final_output = resolve_output_path(source_path, output_path)
    if emit_source:
        stem, _ = os.path.splitext(final_output)
        source_out: str | None = f"{stem}{compiler.source_extension}"
    else:
        source_out = None

    target_label = "C11" if compiler.name == "gcc" else "LLVM IR"

    print(file=sys.stderr)
    print(f"  {_BOLD}clause{_RESET} {_DIM}natural language compiler{_RESET}", file=sys.stderr)
    print(f"  {_DIM}{'─' * 40}{_RESET}", file=sys.stderr)
    _status("📄", f"source:   {_CYAN}{source_path or '<inline>'}{_RESET}")
    _status("🎯", f"output:   {_CYAN}{final_output}{_RESET}")
    _status("🧠", f"router:   {provider.name} ({provider.model})")
    _status("⚙", f"compiler: {compiler.name} ({target_label})")
    print(file=sys.stderr)

    status = LiveStatus(
        text,
        provider=provider,
        narrate=narrate,
        fallback_stage=f"generating {target_label}",
    )
    status.start()
    t0 = time.time()
    try:
        generated_code = provider.generate_code(text, prompts.system, verbose=verbose)
    except ProviderError as e:
        raise ProviderError(f"code generation failed: {e}") from e
    finally:
        status.stop()

    gen_time = time.time() - t0
    lines = generated_code.count("\n") + 1
    _status("✓", f"{_GREEN}generated {lines} lines of {target_label} in {gen_time:.1f}s{_RESET}")

    if verbose:
        print(f"\n{_DIM}{'─' * 40}{_RESET}", file=sys.stderr)
        print(generated_code, file=sys.stderr)
        print(f"{_DIM}{'─' * 40}{_RESET}\n", file=sys.stderr)

    previous_errors: list[str] = []
    for attempt in range(1 + config.max_retries):
        msg = (
            f"compiling {target_label} -> native binary ..."
            if attempt == 0
            else f"retry {attempt}/{config.max_retries} after repair ..."
        )
        _status("🔨", msg)

        t1 = time.time()
        result: CompileResult = compiler.compile(
            generated_code,
            final_output,
            optimization=config.optimization,
            keep_source=source_out,
        )
        compile_time = time.time() - t1

        if result.success:
            _status("✓", f"{_GREEN}compiled in {compile_time:.1f}s{_RESET}")
            if result.warnings:
                _status("⚠", f"{_YELLOW}warnings:{_RESET}")
                for warning in result.warnings.splitlines()[:5]:
                    print(f"      {_DIM}{warning}{_RESET}", file=sys.stderr)
            break

        _status("✗", f"{_RED}compilation failed{_RESET}")
        if verbose or attempt == config.max_retries:
            for err in result.errors.splitlines()[:10]:
                print(f"      {_DIM}{err}{_RESET}", file=sys.stderr)

        if attempt < config.max_retries:
            _status("🔧", f"{_YELLOW}repairing...{_RESET}")
            repair_status = LiveStatus(
                f"Fix compilation errors:\n{result.errors[:500]}",
                provider=provider,
                narrate=False,
                fallback_stage=f"repairing {target_label}",
            )
            repair_status.start()
            try:
                generated_code = provider.repair_code(
                    generated_code,
                    result.errors,
                    prompts.system,
                    prompts.repair,
                    previous_errors=previous_errors,
                    verbose=verbose,
                )
                previous_errors.append(result.errors)
                repair_lines = generated_code.count("\n") + 1
                _status("✓", f"{_GREEN}repaired ({repair_lines} lines){_RESET}")
            except ProviderError as e:
                raise ProviderError(f"repair failed: {e}") from e
            finally:
                repair_status.stop()
        else:
            raise RuntimeError(
                f"Compilation failed after {config.max_retries} repair attempts.\n"
                f"Errors:\n{result.errors}"
            )

    binary_size = os.path.getsize(final_output)
    size_str = (
        f"{binary_size / 1024:.1f} KB"
        if binary_size < 1024 * 1024
        else f"{binary_size / (1024 * 1024):.1f} MB"
    )

    print(file=sys.stderr)
    _status("✅", f"{_GREEN}{_BOLD}Build succeeded{_RESET}")
    _status("📦", f"binary: {_CYAN}{final_output}{_RESET} ({size_str})")
    if source_out:
        _status("📝", f"source: {_CYAN}{source_out}{_RESET}")
    print(file=sys.stderr)

    return final_output
