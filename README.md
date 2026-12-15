# Adaptive Auth Orchestrator

> Risk-based authentication orchestration for **login, Pix and credit** flows. Frictionless when
> risk is low, the *right* challenge when it is not, and every cent of cost **attributed to the
> cost center that consumed it**.

![CI](https://github.com/YOUR_USER/adaptive-auth-orchestrator/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-MIT-blue)
![Status](https://img.shields.io/badge/status-phase%200%20foundation-orange)

> **Portfolio project.** Built from zero with AI-assisted development (vibecoding + agentic AI)
> under human product ownership. See [`docs/ai-development-log.md`](docs/ai-development-log.md)
> for how work was split between human and agents. Uses simulated providers and synthetic data only.

## The problem
Banks and fintechs apply the same authentication friction to everyone (always OTP, always
biometrics), which hurts conversion and burns money on SMS/WhatsApp/biometric calls, or they cut
friction and lose to fraud. Meanwhile the platform cost lands on a single cost center, hiding who
actually drives it.

## The solution
```
event (login | pix | credit | profile_change)
  → parallel enrichment (device, bureau, behavior) with per-provider timeouts
  → risk score + reason codes
  → versioned policy engine
  → allow | step-up(factor) | deny | manual review
  → cheapest factor that meets the required assurance level
  → audit trail + cost event (attributed to the consumer) + feedback to the lake
```
- **Deterministic, auditable decision path** (p95 < 300 ms). No LLM in the critical path ([ADR-0002](docs/architecture/adr/0002-no-llm-in-critical-path.md)).
- **LLM agents out-of-band** (LangGraph + Claude): decision explanations, case review, policy optimization, pattern investigation.
- **FinOps built in**: per-attempt cost frozen with price version, showback by cost center × factor ([ADR-0003](docs/architecture/adr/0003-cost-attribution.md)).

## Documentation
| | |
|---|---|
| Product | [PRD](docs/product/PRD.md) · [Roadmap](docs/product/roadmap.md) · [Metrics](docs/product/metrics.md) |
| Architecture | [Overview](docs/architecture/overview.md) · [Data model](docs/architecture/data-model.md) · [ADRs](docs/architecture/adr/) |
| AI-assisted dev | [Development log](docs/ai-development-log.md) · [CLAUDE.md](CLAUDE.md) |

## Stack
FastAPI · Python 3.12 · PostgreSQL · Redis · LangGraph + Claude (behind an `LLMProvider` port) ·
DuckDB/Parquet (lake in the prototype) · Next.js (Phase 4) · Langfuse · Docker · GitHub Actions

## Quick start
```bash
cp .env.example .env
make up                    # API + Postgres + Redis
curl localhost:8000/health
make install lint type test
```

## Roadmap
Phase 0 foundation (this release) → 1 decision engine + simulators → 2 factors, policies, budgets →
3 lake + agents + evals → 4 dashboard + deploy. Details in [roadmap](docs/product/roadmap.md).

## License
MIT
