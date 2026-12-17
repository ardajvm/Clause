# Clause Usage Guide

[Back to README](README.md)

## Installation

### Linux / macOS
```sh
curl -fsSL https://raw.githubusercontent.com/ardajvm/Clause/main/install.sh | bash
```

### Windows (PowerShell)
```powershell
irm https://raw.githubusercontent.com/ardajvm/Clause/main/install.ps1 | iex
```

### From Source
```sh
git clone https://github.com/ardajvm/Clause.git
cd Clause
pip install -e .
```

### Compiler Requirements
- **GCC backend (`-C gcc`):** `gcc` installed on `PATH` or in standard system/MinGW/MSYS2 locations.
- **LLVM backend (`-C llvm`):** `clang` (or `llc` + system linker) installed on `PATH` or in standard LLVM installation directories.

## Quickstart

```sh
clause doctor
clause config init
clause config set routers.groq.api_key YOUR_API_KEY
clause run -c 'Print "Hello, World!" to stdout.' -C llvm
```

## Commands

| Command | Description |
|---|---|
| `clause build <file \| -c text>` | Compile source to a native binary |
| `clause run <file \| -c text> [-- args...]` | Compile to a temporary directory and execute |
| `clause emit <file \| -c text>` | Print generated intermediate code (`C11` or `LLVM IR`) |
| `clause config <init \| show \| get \| set \| unset \| path>` | Manage `config.toml` / `.clause.toml` |
| `clause models` | List available models from the active router |
| `clause doctor` | Check compilers, config files, and API key readiness |
| `clause version` | Print Clause version |

## Common Flags (`build`, `run`, `emit`)

| Flag | Description |
|---|---|
| `-c, --text` | Inline program specification |
| `-C, --compiler` | Target compiler: `gcc` (C11) or `llvm` (LLVM IR) |
| `-r, --router` | AI router: `groq` or `openrouter` |
| `-m, --model` | Model ID for the selected router |
| `-k, --api-key` | API key override |
| `-p, --profile` | Named `[profiles.<name>]` preset from config |
| `--config` | Explicit path to a TOML config file |
| `--temperature` | Sampling temperature (default: `0.0`) |
| `-e, --effort` | Reasoning effort (`low`, `medium`, `high`) when supported |
| `-t, --timeout` | HTTP request timeout in seconds |
| `--emit-source` | Save generated `.c` or `.ll` alongside the binary (`build` only) |
| `--debug` | Compile with `-O0` (`build` only) |
| `--narrate` | Live sidecar narration during compilation |
| `-v, --verbose` | Print generated code and router calls |

## Configuration

Clause resolves settings in the following precedence order:

1. CLI flags (`-C`, `-r`, `-m`, `-k`, `-p`, etc.)
2. Environment variables (`CLAUSE_COMPILER`, `CLAUSE_ROUTER`, `CLAUSE_MODEL`, `CLAUSE_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`)
3. Selected profile (`[profiles.<name>]`)
4. Project-local `.clause.toml` (searched in current and parent directories)
5. Global `~/.config/clause/config.toml`
6. Built-in defaults

### Configuration Examples

```sh
# Initialize global config.toml
clause config init

# Store API key and default compiler
clause config set routers.groq.api_key "YOUR_KEY"
clause config set default_compiler llvm

# Inspect config (API keys are masked by default; pass --reveal to show full value)
clause config show
clause config path
```

Example `.clause.toml` with profiles:

```toml
default_compiler = "llvm"
default_router = "groq"

[profiles.fast]
model = "openai/gpt-oss-20b"
effort = "low"
```

Run with a profile:

```sh
clause build examples/hello.txt -p fast
```
