# Security Policy

## Handling API Keys

- **Never commit** `config.toml`, `.clause.toml`, or any file containing `GROQ_API_KEY` / `OPENROUTER_API_KEY` to version control.
- `.clause.toml` is listed in `.gitignore` by default so project-local overrides stay on your machine.
- Use environment variables (`GROQ_API_KEY`, `OPENROUTER_API_KEY`, `CLAUSE_API_KEY`) or `clause config set routers.<router>.api_key <KEY>` instead of hardcoding keys in scripts.
- `clause config show` masks API keys by default; pass `--reveal` only when you explicitly need to inspect the full value.

## Reporting Vulnerabilities

If you discover a security issue in Clause, please open a private report or issue at https://github.com/ardajvm/Clause/issues without including live credentials.
