# ADR-0044: Case context on the review desk: score breakdown and the subject's history
**Status:** Accepted · **Date:** 2026-12-18

## Context
Redesign step D3 rebuilds the analyst's case desk. The benchmark consoles show, next to a held
transaction, *why* the score is what it is and what the same customer did before. Until now the
case detail (ADR-0039) carried the score and the reason codes but not the points of each rule,
and the only history was the agent's, aggregated from the lake (ADR-0013) and refreshed in
batches. The analyst decides a held Pix within minutes, so the context must be exact and
current, and it must not widen what personal data the desk exposes.

## Decision
1. **Score breakdown, recomputed at read time.** The decision's audit entry already freezes
   the event and its signal snapshot. `score_breakdown(event, assessment)` replays the scorer
   that made the decision and returns each rule's points, the raw total, the cap and whether
   it was capped. The scorer stays the single source: `score()` is now the capped sum of
   `contributions()`, with no change in behavior.
   - Only deterministic scorers listed in `REPRODUCIBLE` are replayed (today `rules-v1`).
   - The breakdown is returned **only if it reproduces the recorded score and reason codes
     exactly**; otherwise `score_breakdown` is `null` and the desk shows the recorded facts
     alone. A wrong explanation is worse than none.
   - Reason codes added by the policy (for example `HIGH_VALUE_TRANSACTION`) carry no points;
     the desk shows them as policy rules.
   - Nothing is stored: no new table, no change to the decision path (ADR-0002).
2. **The subject's history from the audit log.** `GET /ops/reviews/{event_id}/history`
   (role `analyst`, `limit` 1–50, default 20) lists the earlier decisions of the case's
   subject, most recent first: time, consumer, use case, channel, value, outcome, score,
   reason codes, whether it came from the same device, and the verdict when one was recorded.
   A summary counts decisions, outcomes, verdicts and distinct devices; `truncated` says when
   there is more.
   - The audit log is the source of truth and is current; the lake stays for analytics and
     the agent.
   - It is served **only for a case in the queue**, like the opinion (ADR-0039): a decided or
     unknown case answers 404 `CASE_NOT_FOUND`.
   - **No identifiers leave the API**: neither `subject_id` nor `device_id`; only
     `same_device`. Event ids are already visible to the analyst.
   - `AuditLog.for_subject(subject_id, type, limit)` is a read-only port method; the history
     folds repeated entries of one event to the latest.
3. **Migration 0017** adds a partial expression index on the audit log,
   `(payload -> 'event' ->> 'subject_id', sequence) WHERE type = 'decision'`. It creates an
   index only: no row of `audit_event` is touched, so the append-only rule holds.

4. **The desk in the dashboard** (step D3b). `/reviews/{id}` shows, beside the queue (hidden
   on narrow screens), the held Pix's deadline as a live countdown that turns red under five
   minutes, the score breakdown (scorer points apart from policy rules), the customer's
   history, the agent's opinion and the verdict.
   - The queue and the history are context: if the API cannot give them, the case still
     opens without them.
   - **A verdict always asks for confirmation** in a dialog that repeats the verdict, the case
     and whether it differs from the agent's recommendation. ⌘/Ctrl+Enter only opens that
     dialog; `1`/`2`/`3` only choose. Nothing records on a single key.
   - After recording, the next case in the queue opens with the confirmation of the one just
     recorded (on by default, one checkbox to turn off). If that case was decided meanwhile,
     the desk goes back to the queue.

## Consequences
- The analyst sees points per rule and the customer's recent behavior without leaving the case,
  and the numbers always match the recorded decision.
- A case decided by a scorer that cannot be replayed (a future model) shows no breakdown until
  that scorer is added to `REPRODUCIBLE` with its own reproducibility test.
- History reads cost one indexed query per case open. Alembic cannot compare expression
  indexes, so the schema test skips this one and an integration test checks it.
