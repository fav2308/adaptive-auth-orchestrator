# CLAUDE.md — instructions for AI coding agents

This project is built with AI-assisted development (vibecoding + agents) under human product
ownership. Read this file before changing anything. Also see `AGENTS.md`.

## Product in one paragraph
A risk-based adaptive authentication orchestrator for login, Pix and credit flows. For each event
it enriches signals (device fingerprint, bureaus, behavior), computes a risk score, applies a
versioned policy and chooses the cheapest/least-friction authentication factor that meets the
required assurance level. Every cost is attributed to the consumer (cost center) that triggered it.
See `docs/product/PRD.md`.

## Non-negotiable architecture rules
1. **No LLM in the critical decision path.** Decision = deterministic score + versioned policy,
   p95 < 300 ms. LLM agents (LangGraph + Claude) live out-of-band (ADR-0002).
2. **Ports & adapters.** External providers (device, bureau, biometrics, OTP, LLM) are behind
   interfaces in `src/orchestrator/ports/`. Real integrations and simulators are adapters.
3. **Every request carries a consumption context**: `consumer_id`, `cost_center`,
   `business_unit`, `use_case`. Reject requests without a registered consumer (ADR-0003).
4. **Cost is a first-class event**, frozen at write time with `price_version`. Append-only.
   Shared enrichment cost is attributed to **whoever triggered the query** (ADR-0003).
5. **Audit trail is append-only.** Never update or delete `audit_event` / `cost_event` rows.
6. **Idempotency** by key on every state-changing endpoint.
7. **Fail-safe by event type**: provider down → login degrades with more friction; high-value Pix
   denies; never fail open silently. Product-owner exception (ADR-0024, from `policy-v3`): on
   login, a bureau-only outage is not "degraded"; it adds risk points and is recorded as a
   reason code. A device-provider outage still degrades login.
8. **Security floor per event type is not overridable by a consumer policy.**
9. **LGPD**: mask personal data before any LLM call; never store raw biometrics, only result + reference.
10. **Public repo**: no real credentials, no real personal data, only synthetic data.

## Layout
```
src/orchestrator/
  api/        HTTP layer (thin, no business logic)
  domain/     entities, scoring, policy engine, factor selection (pure, no I/O)
  ports/      interfaces for external systems
  adapters/   simulators and real provider clients
  agents/     out-of-band LangGraph agents
  infra/      db, redis, observability
tests/unit/ tests/integration/ evals/
web/          operator dashboard (Next.js, TypeScript; BFF, pt-BR + en-US), ADR-0040
```

## Commands
- `make install` · `make lint` · `make type` · `make test` · `make up` / `make down`
- Dashboard: `make web-install` · `make web-check` (lint, typecheck, Vitest, build) ·
  `make web-e2e` (Playwright tours, mock API). Every UI text goes in both
  `web/src/i18n/pt-BR.ts` and `en-US.ts`; the operator key never reaches the browser.
- Tests must pass with **all providers and LLMs mocked**. Quality of LLM output is measured in
  `evals/`, never in unit tests.

## Conventions
- Python 3.12, full type hints (`mypy --strict`), Pydantic v2, ruff for lint/format.
- Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).
- Small PRs. Any architectural decision gets an ADR in `docs/architecture/adr/`.
- Money is `Decimal` in BRL, never float.
- Add a test with every behavior change. Coverage floor: 90%.

## When unsure
Ask the product owner (human) instead of guessing business rules. Prefer the simplest
thing that satisfies the PRD, and record trade-offs in an ADR.
