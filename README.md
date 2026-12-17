# Clause

[![CI](https://github.com/ardajvm/Clause/actions/workflows/ci.yml/badge.svg)](https://github.com/ardajvm/Clause/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

*A programming language written in natural language, compiled to native machine code via GCC or LLVM.*

```text
Source (Natural Language) -> AI Frontend (Groq / OpenRouter) -> Compiler Backend (GCC / LLVM) -> Native Machine Code
```

## Why Clause?

Every generation of programmers has looked at the previous generation's languages and asked how much of the machine we still have to describe by hand. From raw opcodes to assembly, from C to high-level languages, each step pushed abstraction closer to human intent.

The logical conclusion of that progression is a programming language where you state what the program must do directly in natural language—and compile it straight to native machine code. Clause is built as a real programming language around that premise:

- **Zero syntax errors.** There is no rigid punctuation grammar to mistype.
- **Zero learning curve.** You already speak the language.
- **Zero boilerplate.** State the logic; let the compiler lower it to C11 or LLVM IR.
- **Target choice.** Compile to native binaries through either **GCC** (`C11`) or **LLVM** (`LLVM IR`).

## Determinism via Solution-Space Constraint

Natural language can admit multiple valid interpretations. For example:

```text
Sort the list [1, 5, 2, 4, 3].
```

On its own, this statement allows two distinct behaviors: ascending order or descending order. Rather than leaving behavior to chance, Clause achieves determinism by **constraining the solution space** until only one concrete meaning remains:

1. **Asking the User:** When an expression admits multiple valid outcomes, Clause narrows the solution space with a targeted question—for example, *"Should the list be sorted in ascending or descending order?"*—and compiles according to the answer.
2. **Contextual Inference:** When surrounding context or relationships in the specification resolve the choice, Clause infers the single intended behavior and constrains the solution space automatically.
3. **Ambiguity Error:** If neither disambiguation nor contextual inference can collapse the solution space to a single concrete behavior, the compiler rejects the input with an **Ambiguity Error**—marking the boundary where the source is not yet concrete enough to compile.

## How It Works

Clause replaces a traditional parser with an AI semantic frontend connected directly to **Groq** or **OpenRouter**, then lowers the program through **GCC** or **LLVM** with automatic error repair:

- **GCC backend:** Lowers source to standard C11 with automatic `#include`-based library linking.
- **LLVM backend:** Lowers source directly to LLVM IR (`.ll`) and compiles via `clang` or `llc`.
- **Self-repair:** Compiler diagnostics and prior failed attempts are fed back into the frontend automatically until the build succeeds or the retry budget is exhausted.

## Quick Example

```sh
clause run examples/fibonacci.txt -C llvm -- 10
```

```text
  clause natural language compiler
  ────────────────────────────────────────
  📄 source:   examples\fibonacci.txt
  🎯 output:   ...\fibonacci.exe
  🧠 router:   groq (openai/gpt-oss-120b)
  ⚙ compiler: llvm (LLVM IR)

  ✓ generated 55 lines of LLVM IR in 6.7s
  🔨 compiling LLVM IR -> native binary ...
  ✓ compiled in 0.2s

  ✅ Build succeeded
  📦 binary: ...\fibonacci.exe (142.5 KB)

55
```

## Documentation

- **[Usage Guide (`USAGE.md`)](USAGE.md)** — Installation (`install.sh` / `install.ps1`), CLI commands, flags, profiles, and layered configuration.
- **[Changelog](CHANGELOG.md)** — Release history.
- **[Contributing](CONTRIBUTING.md)** — Development setup and guidelines.
- **[Security](SECURITY.md)** — Handling API keys and reporting issues.

## License

[MIT](LICENSE)
