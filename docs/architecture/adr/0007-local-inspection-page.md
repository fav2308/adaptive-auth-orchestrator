# ADR-0007: Local inspection page before the Phase 4 dashboard
**Status:** Accepted · **Date:** 2026-12-15

## Context
After Phase 1, the product owner wanted to see decisions and costs on a screen. The roadmap
places the real dashboard (Next.js, showback, case review) in Phase 4.

## Decision
1. Ship a **read-only inspection page** at `/inspect`, served by the API as a single static
   HTML file with plain JavaScript. It has no build step and no frontend stack, so it does not
   pre-empt the Phase 4 choice.
2. The page reads JSON endpoints under `/inspect/api/*`: recent decisions (from the audit trail),
   cost showback per cost center × item (from the cost ledger), audit-chain verification, and
   demo scenarios. Scenarios call the real `POST /v1/decisions`. Nothing bypasses the decision core.
3. **No authentication, so it is disabled by default.** It is mounted only when
   `AAO_INSPECT_ENABLED=true` (set in `.env.example` for local compose). It must never be
   enabled in a shared or production environment.
4. Demo profiles (pinned device and subject ids, plus keys whose provider is always down) are
   synthetic and live in `adapters/demo_profiles.py`.
5. Data is rendered with `textContent` only (no `innerHTML`), to avoid XSS from stored values.

## Consequences
+ The product owner can exercise every branch of the decision core, and check costs and
  audit integrity, without `curl`.
+ The read ports added (`AuditLog.recent`, `CostLedger.summary`) are reusable by the Phase 4
  dashboard and the showback API (FR-9).
− Chain verification reads the whole audit log. That is fine at prototype volume; in
  production it needs incremental checkpoints.
− The endpoints under `/inspect/api` are not a stable public API and may change in Phase 4.

## Alternatives
- Start the Next.js dashboard now: more work, and it pre-empts Phase 4 decisions.
- Grafana/Metabase over Postgres: a good fit for showback later, but it cannot run scenarios
  and would read tables directly, bypassing the ports.
