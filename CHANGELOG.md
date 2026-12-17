# Changelog

All notable changes to Clause will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-16

### Added

- `clause` CLI with `build`, `run`, `emit`, `config`, `models`, `doctor`, and `version` commands.
- `BaseProvider` (`GroqProvider`, `OpenRouterProvider`) direct HTTP API client with rate-limit retry handling and live model listing.
- `BaseCompiler` (`GccCompiler` for C11 with auto-linking, `LlvmCompiler` for LLVM IR via `clang` / `llc`) with automatic toolchain discovery across Windows, macOS, and Linux.
- Strict-fidelity compiler prompts via `PromptBundle` loader (`clause/prompts.py`).
- Layered TOML configuration (`CLI > Env > Profile > .clause.toml > Global config.toml > Defaults`) with API key masking (`--reveal` opt-in).
- Self-repair compilation loop with error history tracking to avoid repeated error loops.
- `temperature` (default `0.0`) and `--effort` generation controls.
- Live terminal spinner with opt-in `--narrate` sidecar commentary.
- Cross-platform installers (`install.sh`, `install.ps1`), GitHub Actions CI, and example programs under `examples/`.
