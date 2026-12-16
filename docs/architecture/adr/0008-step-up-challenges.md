# ADR-0008: Step-up challenges as append-only attempts
**Status:** Accepted · **Date:** 2026-12-16

## Context
A `step_up` decision (ADR-0005) names a factor but, until Phase 2, nothing ran it. The product
owner set the rules (Phase 2 plan, items A and B): OTP is billed when the provider confirms the
send, biometrics per completed verification, the transactional password is free; 3 wrong
answers and a 5-minute TTL; at most 3 sends; when a send fails, fall back to the next cheapest
factor that meets the assurance; failure is fail-safe. CLAUDE.md rules 5, 6, 7 and 9 apply.

## Decision
1. **The challenge is immutable.** It is created together with the `step_up` decision, in the same
   journal transaction (ADR-0006), with `required_assurance`, `initial_factor`, `expires_at`,
   `max_attempts` (3) and `max_dispatches` (3).
2. **Everything after that is an append-only `FactorAttempt`** (`dispatch`, `verify`, `fallback`),
   ordered by `seq` (PK `challenge_id, seq`). The current state is **derived** by replaying the
   attempts (`derive_state`); there is no mutable status row. A gap or a fact after a terminal
   state is treated as corruption.
3. **API:** `GET /v1/challenges/{id}`, `POST …/dispatch`, `POST …/attempts`, all idempotent per
   consumer. A challenge of another consumer answers 404, like an unknown one.
4. **Answers are never stored, logged or hashed** (OTP code, password, biometric capture
   reference). They are also left out of the idempotency fingerprint. Biometrics keep only the
   result and an opaque provider reference (rule 9).
5. **Provider errors and timeouts** are recorded but neither consume the user's attempts nor
   bill. A failed send makes the factor unavailable and records a `fallback` to the cheapest
   remaining factor with assurance ≥ required, or `exhausted`.
6. **Fail-safe outcome** when attempts run out, the TTL expires or no factor is left: `deny`, or
   `manual_review` for credit (`FAIL_SAFE_OUTCOME` in the domain). Never `allow`.
7. **Billing** is a `cost_event` of category `factor`, written with the attempt and its audit
   entry in one transaction, frozen at the price in force (ADR-0003).
8. **One provider call per challenge at a time.** Dispatch and verify hold a per-challenge lock
   (Redis when configured, shared across processes; 30 s expiry) around the provider call. A
   concurrent request gets 409 `CHALLENGE_BUSY` before calling the provider, so the provider
   never bills a call that cannot be recorded. The `(challenge_id, seq)` key stays as a backstop.
9. **Only a registered, active consumer** may read or act on its challenges (403 otherwise), as
   for decisions (ADR-0003).
10. **One challenge per decision, not per event.** Deciding an event again with a new idempotency
    key records a new decision, as in Phase 1, and its `step_up` opens a new challenge
    (`challenge.event_id` is indexed, not unique; migration 0008). **Confirmed by the product
    owner on 2026-12-16.**

## Consequences
+ Every step is auditable and reproducible from the attempt log. Concurrent answers to the same
  challenge collide on `(challenge_id, seq)` and the loser gets a clear retry error.
+ The decision and its challenge cannot diverge: they are written atomically.
− Deriving state replays all attempts on each call. That is fine with at most a handful of
  attempts per challenge.
− The simulators accept fixed SYNTHETIC answers (`123456`, `2468`, `capture-demo-ok`). Real
  provider adapters are a later phase.

## Alternatives
- A mutable `challenge.status` column: simpler reads, but it breaks rule 5 and loses history.
- Billing every send attempt, including failures: rejected by the product owner (only effective
  results are billed).
