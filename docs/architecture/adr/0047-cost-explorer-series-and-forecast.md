# ADR-0047: Cost explorer: daily series, forecast per cost center, cost per item
**Status:** Accepted · **Date:** 2026-12-18

## Context
Redesign step D6. Showback (ADR-0039) answers "what did each cost center spend this month",
as one total per consumer, use case and item. FinOps also needs to see the month move: spend
per day and per category, which cost center will pass its budget and when, and what each
factor costs per use, to compare them.

## Decision
1. **One read-only endpoint**, `GET /ops/costs?period=YYYY-MM` (FinOps), returning:
   - `days`: spend per Brasília day of the elapsed month, split by category (factor,
     enrichment, LLM);
   - `cost_centers`: every cost center with consumers or spend, with its spend per day, its
     budget, the burn rate and straight-line projection of the overview (ADR-0046), and an
     **overrun status**: `reached` (the running total went above the budget, with the day),
     `forecast` (at the month's pace it passes the budget on a given day of this month),
     `within`, or `no_budget`. Riskiest first;
   - `items`: month totals per category, item and provider: events, total, **average cost per
     event** and share of the month, most expensive first.
2. **One grouped query.** A new port method, `CostLedger.daily_costs(period)`, groups the cost
   events per day, cost center, category, item and provider in SQL. Everything else is pure
   (`domain/cost_series.py`). It reads through `ix_cost_event_ts` (migration 0018).
3. **The forecast is an estimate and says so.** It is the month's spend divided by the days
   begun, carried to the month's end, the same as the overview's projection. It is never
   written to the ledger and changes nothing: budgets only alert (product decision C).
4. Above the budget means strictly above, like the `over_budget` flag of a cost event.

5. **Screens (D6b).** The explorer opens the showback page, above the matrix and the budgets
   (which the guided tour points at). It draws the days as bars stacked by category in the
   palette's slot order (factor, enrichment, LLM), each cost center's forecast as a card with
   a small trend and its status in words with an icon (never by color alone), and the items
   as a table with each one's share of the month. If it fails, the rest of the page stays.

## Consequences
- The cost explorer (D6b) needs no arithmetic on money in the browser beyond drawing.
- A pace that changes within the month (a launch, a campaign) is not modeled; the forecast is
  a straight line on purpose, simple to explain.
