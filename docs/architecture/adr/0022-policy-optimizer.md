# ADR-0022: Policy optimizer: bounded diffs, backtested, submitted as drafts only
**Status:** Accepted · **Date:** 2026-12-16

## Context
Policies are versioned TOML files that go through a lifecycle (ADR-0011):
draft → shadow → active, each transition with an `approved_by`.
The backtest (ADR-0017) measures a scorer+policy candidate on the labeled lake.

The Phase 3 plan (step 10) asks for an agent that:
- proposes a policy diff;
- runs the backtest;
- submits the result as a draft to the existing lifecycle;
- **never activates**: approval stays with a person through `approved_by`;
- respects the security floor.

The constraints are:
- no LLM in the decision path (ADR-0002): the agent changes files, never decisions;
- the security floor lives in code and no policy can weaken it (FR-11);
- the model sees no personal data and no labels (ADR-0018, ADR-0019).

## Decision
1. **A diff is the score bands of one use case.**
   - The run is about one use case (`--use-case`). The model returns the complete new band
     list for it, in the policy-file format (`{"max_score", "outcome"}`).
   - Nothing else can change: `min_confidence`, the fail-safe matrix (`on_degraded`) and the
     high-value rules stay human-owned. The security floors are in code, outside any policy.
2. **Deterministic check before any backtest** (`domain/policy_diff.py`). A diff is rejected
   when:
   - it changes nothing, or its bands are invalid (not ascending, not ending at 100, more than
     8 bands, unknown outcome);
   - more than 20 of the 101 scores change outcome;
   - any score moves more than 2 ranks on the scale allow < step_up:low <
     step_up:substantial < step_up:high < manual_review < deny;
   - a changed score gets an outcome weaker than the use case's floor (below its minimum
     assurance, or not `deny` from `deny_from_score`). The floor would override it at decision
     time anyway; the check keeps drafts from *writing* such rules.
   The model gets one retry with the list of violations; a second rejection fails the run.
3. **Agent `policy-optimizer` v1** (LangGraph): `baseline` → `suggest` → `check` →
   `evaluate` → `propose`.
   - `baseline` and `evaluate` call the read-only `backtest` tool: one policy, a fixed window
     of the lake, a fixed scorer (default `rules-v1`). It returns aggregates only.
   - `suggest` is one LLM call at high effort (two with the retry). The model sees the current
     bands, the floor and the aggregate metrics: no event, subject, device or label.
   - `propose` writes a `policy_draft` proposal with the diff, both metric sets, the gate
     result and the candidate policy.
   - Limits: 2 LLM calls, 80k tokens, R$ 3.00, 2 tool calls, 16 graph steps.
4. **Gate: no security regression.** The candidate becomes a draft only if, overall and in the
   use case, fraud and attack interception do not drop and the fraud value let through does
   not grow. Friction and cost may move either way: weighing them is the reviewer's call. A
   candidate that fails the gate is kept as a proposal (with the regressions) and not
   registered.
5. **Submission = registration as draft, nothing more.**
   - The candidate is labelled `<base>-opt-<8 hex of its content>`: the same suggestion on
     the same base registers once.
   - It is registered with `approved_by = policy-optimizer`, so the history shows who wrote
     it. The person who asked is in the agent run (`requested_by`).
   - The service only gets a `PolicyDrafts` port (`register`, `overview`), without
     `transition`: it cannot shadow or activate. A person runs
     `policies shadow|activate <version> --approved-by <name>`.
6. **Billing.** Runs are billed to the internal consumer `risk-platform` (CC-9100), on demand
   or scheduled (Phase 3 decision 3).
7. **CLI.** `policies optimize --use-case <uc> --by <user> [--lake] [--base] [--days]
   [--scorer] [--scheduled]`. The `fake` backend has a deterministic template: the top 5 scores
   of the first `allow` band ask for the floor's factor (at least `low`).

## Consequences
- Drafts are small, explainable and comparable: each one carries its backtest next to the
  baseline's.
- The optimizer can only tighten or loosen bands a little at a time. A larger redesign is
  still a human-written policy file.
- The gate guards against security regressions only. Whether the friction or cost change is
  worth it, and the business rules behind thresholds, remain the product owner's decision
  (rule fine-tuning is planned separately).
- The backtest is still blind to which factors each attack defeats (open question from
  step 5), so a step-up counts as an interception whatever the factor.
