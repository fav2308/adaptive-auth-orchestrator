# ADR-0048: Read-only policy viewer
**Status:** Accepted · **Date:** 2026-12-18

## Context
Redesign step D7. Analysts and FinOps ask "why did this score get a step-up?" and "what will
the shadow version change?". The answers live in the policy files and in code (the security
floors), readable only with the CLI. Product decision B keeps the policy lifecycle in the CLI
with a named approver: the dashboard must show policies, never change them.

## Decision
1. **`GET /ops/policies`**, for both roles, **read-only**: no route writes a policy. It answers
   from `PolicyRegistry.current()`, the same snapshot the critical path reads.
2. Per use case it returns the policy's **score bands**, its fail-safe (`on_degraded`, minimum
   confidence) and high-value rules, the **security floor** (in code, CLAUDE.md rule 8), and
   the **effective bands**: the policy's outcome of every score after the floor's minimum
   assurance and automatic deny, merged into ranges. The floor's hard blocks depend on reason
   codes, not on the score, and are listed with the floor.
3. The policy-wide rules (new-account Pix limit, face enrollment, face instead of review,
   bureau selfie, SIM check, OTP suspension) are returned as recorded, in the order the
   decision applies them.
4. **Active vs shadow.** With a shadow version, `changes` lists the score ranges, per use case,
   whose effective outcome differs. A consumer override can only tighten the result and is
   per consumer, so it is not part of this view.
5. The transition history and drafts stay in the CLI (`policies list|history`); the viewer
   shows what is in force.

6. **The screen (D7b)**, `/policies`, both roles, `g p`. A shadow comes first: score ranges
   that change, then the fail-safe and high-value settings and the policy-wide rules it adds,
   removes or sets differently (compared in the browser, from the two views). Then one panel
   per use case: the effective bands as a 0–100 ribbon in the outcome colors of the overview,
   each range labeled below it in text (never by color alone), and a table with the policy's
   outcome next to the effective one, marking where the floor raised it. The page has no
   button that changes anything.

## Consequences
- An operator can read a decision's trace (ADR-0045) next to the rule that produced it.
- Nothing new is stored. A policy change still needs `policies shadow|activate --approved-by`.
