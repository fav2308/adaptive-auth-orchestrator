# ADR-0045: Decision explorer and trace, with time and cost per step
**Status:** Accepted · **Date:** 2026-12-18

## Context
Redesign step D4. The consoles used as a benchmark let an operator find any decision and open
it as a timeline: which providers were called, how long each took, what it cost, which rule
changed the outcome. Every fact needed is already in the decision's audit entry and the cost
events it triggered, except the time of each stage: only the total `latency_ms` and each
provider's latency were recorded.

## Decision
1. **Stage times are recorded with each new decision** as `timings_ms` in the audit payload:
   `enrichment`, `scoring`, `policy`, `rules` and `shadow`, in milliseconds to three decimals,
   each measured since the previous one with `perf_counter`. They are measured, never decided
   on. The cost is five clock reads per decision, well inside the p95 budget. Older decisions
   have no `timings_ms`; their trace shows provider latencies and the total only.
2. **The trace is reshaped from what was recorded, never recomputed.**
   `build_trace(payload, decided_at, cost_events)` is pure. It returns stages, each with its
   time, cost and steps:
   - enrichment: one step per provider (status, latency, the cost events it billed);
   - scoring: the scorer, score, confidence and codes;
   - policy: the policy version, outcome and required assurance;
   - rules: each rule section the decision wrote (face instead of review, face enrollment,
     onboarding, Pix limit, OTP suspension, SIM check, bureau selfie), then the factor with
     its estimated cost, which is not billed;
   - shadow: the shadow policy and the shadow scorer, which are audit only and cost nothing.

   A cost event goes to the step of the provider that made it. One that no step claims is
   listed as `other_costs`, never dropped, so the trace's cost always equals the ledger's.
3. **Search** `GET /ops/decisions`, filtered by use case, outcome, consumer, cost center,
   reason code, score range and time range (`since` inclusive, `until` exclusive, with a
   time zone):
   - results are most recent first; keyset pages use `before` (a sequence) and `next_before`;
     `limit` is 1–200, default 50;
   - `DecisionQuery` and `matches` define the filter once: the in-memory log uses them and
     the Postgres query mirrors them; crossed ranges answer 422;
   - each row carries the list facts: value, outcome, score, codes, factor, latency, cost
     billed at decision time, degraded, and whether the shadow diverges.
   - since ADR-0052 (5.8) also by `origin` (`app`, `scenario`, `other`), and each row carries
     the app signals' `app_source` and `app_scenario`; the trace carries `app_signals`
     (audited facts only, see ADR-0052's 5.8 notes).
4. **Trace** `GET /ops/decisions/{event_id}/trace`; an unknown event answers 404
   `DECISION_NOT_FOUND`.
5. **Both roles, the same view.** Analysts read why a decision went the way it did, FinOps
   what it cost; neither gets the subject or device id. Rule sections are copied through an
   allow-list of facts, and the shadow scorer's feature snapshots are left out.

6. **The screens** (step D4b). `/decisions` is in both roles' navigation (`g d`):
   - filters sit in one row in a GET form, so the URL is shareable; the dashboard checks each
     value with the API's patterns before calling and drops one that does not match;
   - the period is a window ("last 24 h") that becomes `since` on the server;
   - older pages are links with `before`.

   `/decisions/{id}` shows:
   - the summary: total time, sum of the stages, cost billed and factor estimate;
   - the timeline: one time axis and one hue, stages one after another, providers nested and in
     parallel; a provider that did not answer is marked by a label as well as a colour;
   - each stage with its steps and their cost events; the step list doubles as the
     timeline's table.

   The case desk links each case to its decision's trace.

## Consequences
- An operator can answer "why, how long, how much" for any decision without SQL.
- Search reads the audit table by primary key from the newest entry backwards. Selective
  filters over a large history can read many rows; an expression index on use case and
  outcome is the next step if that shows up in measurements.
- The payload gains one key (`timings_ms`). It is additive, and the append-only rule holds.
