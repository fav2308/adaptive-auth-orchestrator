# Changelog
All notable changes follow [Keep a Changelog](https://keepachangelog.com/) and SemVer.

## [Unreleased]
### Added
- Local inspection page at `/inspect` (ADR-0007): recent decisions, showback per cost center,
  audit-chain verification and 12 one-click demo scenarios. Disabled unless `AAO_INSPECT_ENABLED=true`.
- Phase 1 decision core:
  - Domain model (Decimal BRL money, consumption context, signals, decision, cost event)
  - Consumer registry and context validation
  - Device/bureau ports with deterministic simulators, and a synthetic price catalog
  - Parallel enrichment with timeouts and cost attribution (only effective results are billed)
  - Rule-based risk scorer (`rules-v1`) and versioned policy engine (`policy-v1`) with
    non-overridable security floors (including a hard block on rejected KYC) and a fail-safe matrix
  - Cost-aware factor selection
  - Hash-chained append-only audit log and cost ledger; idempotency keys per consumer
  - `POST /v1/decisions`, with estimated factor and total cost on each decision
  - Postgres journal (append-only triggers) and Redis idempotency; integration CI job
  - ADR-0005 and ADR-0006
- Phase 0 foundation: repo structure, FastAPI skeleton with `/health`, Docker Compose
  (API, Postgres, Redis), CI (lint, types, tests, gitleaks), pre-commit, PRD, metrics, roadmap,
  data model and ADRs 0001–0004.
