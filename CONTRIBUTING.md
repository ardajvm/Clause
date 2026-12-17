# Contributing to Clause

Thank you for your interest in contributing to Clause!

## Development Setup

```sh
git clone https://github.com/ardajvm/Clause.git
cd Clause
pip install -e ".[dev]"
```

## Running Checks

```sh
# Unit tests (no network or external API key required)
python -m unittest discover -s tests -v

# With pytest
python -m pytest tests/ -m "not integration" -v

# Linter
ruff check clause/ tests/
```

## Architecture Guidelines

- **Zero runtime dependencies:** `clause/` must only import from the Python standard library.
- **Extensible base classes:** New AI routers subclass `BaseProvider` (`clause/providers.py`); new compiler targets subclass `BaseCompiler` (`clause/compilers.py`) and register a `PromptBundle` in `clause/prompts.py`.
- **Strict fidelity:** Compiler prompts must instruct the model to implement only what the source specifies without inventing extra I/O.
- **Cross-platform:** Always specify `encoding="utf-8"` when reading or writing files and test Windows/POSIX path handling.

## Pull Requests

1. Fork the repository and create a feature branch.
2. Add or update unit tests for your changes.
3. Ensure `ruff check` and unit tests pass before submitting.
