# Contributing

1. Branch from `main`: `feat/<short-name>`, `fix/<short-name>`.
2. Use Conventional Commits.
3. `make lint type test` must pass; CI enforces it.
4. Open a PR using the template. Architectural changes need an ADR.
5. Never commit secrets or real personal data. Pre-commit runs gitleaks.
