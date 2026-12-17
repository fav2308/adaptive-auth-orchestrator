# ADR-0039: Operator API (`/ops`): FinOps view and review desk
**Status:** Accepted · **Date:** 2026-12-17

## Context
The Phase 4 dashboard needs data that no consumer may see. FinOps sees the spend of **every** cost
center (decision E), and analysts work the manual-review queue. Until now the queue lived in the CLI
(`review queue|suggest|decide`, ADR-0021), and the all-cost-center view lived in `/inspect`,
which is unauthenticated and local only. Operators authenticate with role keys (ADR-0038).

## Decision
1. **FinOps routes** (role `finops`):
   - `GET /ops/showback?period=YYYY-MM[&format=csv]`: one showback report per cost center for the
     month, plus totals. A cost center that recorded spend but has no active consumer any more is
     listed as `unregistered`: spend is never hidden.
   - `GET /ops/llm-costs?limit=N`: LLM use and cost of the recent agent runs, by agent and by
     cost center. It is the same report as `/inspect`.
2. **Review desk routes** (role `analyst`):
   - `GET /ops/reviews`: the queue. Live deadlines come first, earliest first; the rest follow,
     oldest first (ADR-0034). `deadline_passed` is computed by the server's clock.
   - `GET /ops/reviews/{event_id}`: the case, the decision's facts (score, reason codes with
     glossary, policy and scorer version, factor, assurance) and the explanation **if one was
     already generated**. Reading a case never calls a model.
   - `POST /ops/reviews/{event_id}/opinion`: asks the case-review agent. It is billed to the
     internal `risk-platform` consumer, as in the CLI, and is cached unless `refresh`. It returns
     503 `OPINION_DISABLED` without an LLM backend, and 503 `OPINION_UNAVAILABLE` if the run fails.
   - `POST /ops/reviews/{event_id}/verdict`: `{verdict, notes}`. It is final and append-only,
     with the reviewer taken from the key. It records which agent recommendation was seen and
     whether the verdict is `late`. A case already reviewed answers 404 `CASE_NOT_FOUND`.
3. **Both writes need an `Idempotency-Key`**, scoped per operator (`ops:<operator_id>`), apart
   from consumer keys. The same key with the same request replays the response
   (`Idempotent-Replayed: true`); the same key with another request is a 422.
4. **The agent suggests; the analyst decides.** The opinion is never applied by itself, and a
   verdict can be recorded without one.
5. **Wiring:** one `AgentRunner` serves the explainer and the case reviewer. In the API the case
   reviewer has no lake tools, so its history reads "unavailable"; the CLI still accepts `--lake`.

## Consequences
+ The dashboard needs nothing else for v0.1: reads and both writes go through tested, role-checked
  routes.
+ Consumers' isolation is unchanged: `/v1/showback` still returns only the caller's cost center.
− In the API, opinions do not use lake history in v0.1; analysts see the decision's facts only.
− LLM cost is reported over the most recent runs, not by month. That is enough to watch spend;
  monthly totals are in showback, under category `llm`.
