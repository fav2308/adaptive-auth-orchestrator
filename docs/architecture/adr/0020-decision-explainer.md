# ADR-0020: Decision explainer: faithful, cached, internal only
**Status:** Accepted · **Date:** 2026-12-16

## Context
Analysts and support staff need to understand why a decision came out as it did. The answer
is in the reason codes, the score and the signals, but a sentence is easier to read than an
audit payload. The rules this has to follow:
- No LLM may run in the decision path (ADR-0002).
- Every request carries a registered consumer, and that consumer pays (rule 3; Phase 3
  decision 3).
- The explanation is for internal readers only (decision 5).
- Personal data never reaches a model (rule 9).
- An explanation must never contradict the decision.

## Decision
1. **Endpoint.** `GET /v1/decisions/{event_id}/explanation` uses API-key authentication.
   - It explains the caller's **latest recorded** decision for the event.
   - It reads the `decision` audit entry and never re-evaluates the event.
   - If the event belongs to another consumer, the endpoint answers 404, as it does for
     challenges.
   - The response says `audience: internal`.
2. **Facts.** `DecisionFacts` are read from the audit entry through the domain models.
   - Included: use case, channel, amount, outcome, assurance, factor, reason codes, score,
     confidence, degradation, policy and scorer versions, and the device and bureau signals.
   - Left out: **subject and device ids**. They do not help explain the decision, so the
     model never sees them (data minimization).
   - The facts are passed through `mask()` like any prompt.
3. **Glossary.** `REASON_GLOSSARY` gives a pt-BR meaning for every reason code the engine
   emits.
   - It is the deterministic basis the model paraphrases.
   - A test keeps it complete against `scoring.py`, `scoring_v2.py`, `policy.py` and
     `finalize.py`.
4. **Agent.** `decision-explainer` v1 is a LangGraph graph: `explain` → `verify` → `propose`.
   - `explain` makes one LLM call, at **low effort** (default 1, Phase 3 plan), and returns
     structured JSON (`summary`, `factors[]`, `next_step`).
   - `verify` runs a **deterministic faithfulness check**: every reason code of the decision is
     explained exactly once, and no other code appears. An answer that fails the check fails
     the run.
   - The run's limits are 1 LLM call, 30k tokens and no tools.
5. **Cache.** The explanation is stored as a proposal of kind `explanation` about
   `decision:<audit id>`.
   - A later request for the same decision and explainer version reads it back
     (`cached: true`), with no model call and no cost.
   - A new decision for the same event, or a new explainer version, produces a new
     explanation.
   - Failed runs are recorded but never cached: the next request tries again.
   - Two concurrent first requests may both generate an explanation. Both are recorded, and
     the latest is served afterwards.
   - **Idempotency.** The endpoint changes no business state. The only thing it writes is the
     run and its cost, and the cache keyed by the decision (a natural key) makes repeated
     calls idempotent. So it takes no `Idempotency-Key` header.
6. **Errors.**
   - 503 `EXPLAINER_DISABLED` when `AAO_LLM_BACKEND=off` (the default).
   - 503 `EXPLANATION_UNAVAILABLE` when the run does not complete (refusal, unfaithful or
     invalid answer, limit reached, LLM down). The decision itself is never affected.
7. **Backends** (`AAO_LLM_BACKEND`):
   - `off`.
   - `fake`: a deterministic answer built from the glossary (`template_answer`), for the
     demo, tests and CI.
   - `anthropic`: the real model with the credentials of the local machine.

## Consequences
- **Upside:**
  - Analysts get a readable explanation that cannot cite a reason the engine did not give.
  - Each decision pays for at most one explanation, unless a run fails or the explainer
    changes.
- **Faithfulness is only partly guaranteed.**
  - The check covers the reason codes, not the meaning of each sentence.
  - The quality of the text (accuracy against the facts, tone) is measured by the evals in
    step 12, not by unit tests.
- **Not in scope:** text for the end customer, which needs another review (decision 5).
