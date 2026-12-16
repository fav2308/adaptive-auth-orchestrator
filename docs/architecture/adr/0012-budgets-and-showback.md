# ADR-0012: Monthly budgets per cost center and showback
**Status:** Accepted · **Date:** 2026-12-16

## Context
FR-9 asks for showback by cost center and period with CSV export; FR-10 for a monthly budget per
cost center with alerts. The product owner decided that **reaching the budget changes nothing in
security**: it is recorded, alerted and flagged only (decision C). This replaces the PRD's
"degrade to a cheaper factor at 100%".

## Decision
1. **Budget of a cost center** = the sum of `monthly_budget_brl` of its **active** consumers
   (versioned registry, ADR-0009). Today each consumer has its own cost center.
2. **Month** = calendar month in **Brasília time** (`America/Sao_Paulo`), e.g. `2026-12`.
3. **Checked at write time, inside the journal transaction** (ADR-0006), under the audit-chain
   lock: the month-to-date spend is summed, then for each new cost event
   - it is flagged `over_budget` if it takes the spend past the budget (reaching exactly 100% is
     not "over");
   - alerts at **80% and 100%** are stored once per cost center, month and threshold
     (`budget_alert`, unique, append-only) and logged as a `WARNING` on `orchestrator.budget`
     after commit;
   - the audit entry gets `budget: {over_budget_cost_event_ids, alerts}`.
   Decision costs (enrichment) and challenge costs (factors) both count.
4. **Nothing else changes:** no factor is downgraded, no request is refused, the response is the
   same.
5. **Showback:** `GET /v1/showback?period=YYYY-MM[&format=csv]` returns the report of the
   **caller's cost center** (from the API key, ADR-0010): budget, spend, over-budget spend, %
   consumed, remaining, alerts, and lines per consumer × use case × category × item × provider ×
   `price_version`. Amounts always have 4 decimals; CSV uses plain decimals. A cross-cost-center
   view exists only on the local `/inspect` page (ADR-0007) until the Phase 4 dashboard.

## Consequences
+ Spend, alerts and flags are exact under concurrency (tested: 20 parallel writes → 2 alerts,
  10 flagged events) and covered by the audit hash chain.
+ Security never depends on money (CLAUDE.md rule 8 in spirit).
− Each write with costs runs a `SUM` over the month on the `(cost_center, timestamp)` index. That
  is fine at prototype volume; at scale, replace it with an append-only monthly counter.
− Alerts only reach the logs; paging or e-mail is a later integration.
− Rules 1 and 2 were proposed by the agent; the product owner proceeded without objection.
  Confirm them before real budgets are loaded.

## Alternatives
- Degrade the factor at 100% (original FR-10): rejected by the product owner (decision C).
- Compute `over_budget` at read time: avoids the write-time sum, but the flag would change when a
  budget is edited later, which breaks "frozen at write time".
- Budgets in a separate per-cost-center catalog: cleaner if many consumers share a cost center;
  revisit if that happens.
