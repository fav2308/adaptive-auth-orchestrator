# ADR-0046: Overview metrics per role and the North Star
**Status:** Accepted · **Date:** 2026-12-18

## Context
Redesign step D5. The home page of each role only listed links. The benchmark consoles open
on a dashboard that answers "is anything on fire, and are we spending well?". For an analyst
that means the queue and the deadlines; for FinOps it means spend against budget and the
product's North Star (docs/product/metrics.md): **secured authentications per BRL spent, at
constant fraud loss**. Nothing in the code defined a "secured authentication" yet.

## Decision
1. **Two read-only endpoints, one per role**, under the operator API (ADR-0039):
   - `GET /ops/overview/analyst?days=N` (1–31, default 7; analyst): queue health (pending
     cases, live, urgent and passed deadlines, cases without a deadline, oldest case), the
     verdicts of the window per day, late verdicts and the **agreement with the case-review
     agent** (agreed ÷ verdicts recorded after an opinion was seen), and the mix of decision
     outcomes in the window;
   - `GET /ops/overview/finops?period=YYYY-MM` (FinOps): the month's spend against the budget,
     spend per day, burn rate, a straight-line month-end projection, the frictionless rate
     and the North Star.
2. **A secured authentication** is a decision allowed without friction (`allow`) **or** a
   challenge that passed (an audit entry that moved a challenge from `pending` to `passed`).
   A manual review approved by an analyst is not counted: the authentication itself did not
   reach the assurance level. The North Star is `secured ÷ spent`, where spent is every cost
   event of the month (enrichment and factors; LLM runs are out-of-band and are not in the
   ledger). Its inverse, cost per secured authentication, is shown too.
3. **"At constant fraud loss" is not measured here.** It needs fraud labels on approved
   events, which come from the lake and the backtests (Phase 3), not from the live stores. The
   dashboard shows the ratio and says so.
4. **Counts only.** No subject, device or event id leaves the overview. Counts come from the
   stores in SQL (`count`/`sum` grouped by outcome or by day); new port methods
   `AuditLog.outcome_counts`, `AuditLog.passed_challenges`, `CostLedger.daily_spend` and
   `ReviewStore.verdicts`. Migration 0018 adds the indexes they read through
   (`audit_event (type, timestamp)`, `cost_event (timestamp)`,
   `review_verdict (decided_at)`); rows are never updated.
5. **Days are Brasília calendar days**, like the budget month (ADR on budgets). The queue is
   read up to 1,000 cases and the verdicts up to 5,000 per window; above that the overview
   says `truncated` instead of showing a wrong number as exact.
6. "Urgent" is a live deadline at most 5 minutes away, the same value as the case desk clock.

7. **Screens (D5b).** The home page keeps the role's shortcuts (the guided tour points at
   them) and opens on the overview above them. If the overview fails, its error is shown in
   its place and the shortcuts stay. Charts: bars per day anchored to the baseline, the
   budget's daily pace as a dashed line only when it is at most twice the tallest bar (a line
   far above would flatten the bars; then it is named in the legend only), outcomes as one
   stacked bar in the palette's validated order, and every chart's numbers in a table.

## Consequences
- The home page of each role becomes a dashboard (D5b) without new business logic in the UI.
- The definition of a secured authentication is the product owner's to change; it lives in
  one function (`north_star`).
- The projection is an estimate and labeled as one; nothing is written to the ledger.
