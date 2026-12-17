# ADR-0034: A held Pix has a review deadline; past it, the Pix is denied
**Status:** Accepted · **Date:** 2026-12-17

## Context
The new-account Pix limit (ADR-0028) holds a Pix for manual review. The review queue
(ADR-0021) has no deadline: it is oldest first, and the case ends when an analyst records a
verdict in the CLI. The consumer's app has no way to read the verdict. A Pix is instant, so a
customer could wait without end, and without knowing until when. The backtest on
`synthetic-lake-v6` (ADR-0033) shows about one legitimate Pix held every two days, and 14
fraudulent ones for each.

## Decision
Product-owner answers (2026-12-17, all recommendations approved):
- **A. Deadline.** Follow the window the Central Bank allows a payer's institution for the
  fraud analysis of a Pix: **30 minutes by day (06:00 to 20:00, Brasília) and 60 minutes at
  night**, to be confirmed by legal and compliance. It is platform configuration
  (`AAO_PIX_REVIEW_DEADLINE_DAY_MINUTES`, `AAO_PIX_REVIEW_DEADLINE_NIGHT_MINUTES`), not a policy
  threshold, like the go-live of ADR-0032: it applies to the active `policy-v4` too.
- **B. No verdict by the deadline: deny**, reason code `PIX_REVIEW_EXPIRED`. A Pix of value
  never fails open (CLAUDE.md rule 7); the customer can try again.
- **C. Queue order.** Cases with a deadline (held Pix) come first, earliest deadline first;
  the others stay oldest first. The CLI queue and `/inspect` show the deadline.
- **D. A late verdict** is still recorded, marked late: it is still a label. It does not
  change the outcome: the Pix stays denied.
- **E. The consumer reads the status** at `GET /v1/decisions/{event_id}/review` (its own
  events only): `pending`, `released`, `denied` or `expired`, with the deadline. The status is
  derived when read; the first read past the deadline records the expiry in the audit trail
  (append-only). No background job.

## Implementation
Step 1:
- `domain/pix_review.py` is pure: `PixReviewDeadline` (minutes by day and at night, the hours
  where the day starts and the night starts) and `review_deadline(rule, held_at)`.
- Only a Pix sent to manual review gets a deadline (`needs_deadline`). Today that happens only
  through the new-account limit: the Pix bands and fail-safe deny, never review.
- The decision returns `review_deadline` (ISO 8601) and records it in the `decision` audit
  entry. The shadow policy gets none: it holds nothing.

Step 2 (B to E):
- `review_status(deadline, verdict, decided_at, now)` in `domain/pix_review.py` derives the
  status. A verdict on time decides it: `legitimate` → `released`, `fraud` or `inconclusive`
  → `denied` (a held Pix is never released without a clear verdict). With no verdict on
  time, the case is `pending` up to and including the deadline and `expired` after it. A case
  with no deadline (credit) waits for its verdict.
- A verdict recorded after the deadline carries `late = true` (column `review_verdict.late`,
  migration 0015; lake column `review_verdicts.late`). It stays a label for the lake, but the
  status stays `expired`. `review decide` says so.
- `ReviewStatusService` serves `GET /v1/decisions/{event_id}/review`. It reads the caller's
  latest decision for the event; another consumer's event, or a decision not sent to review,
  answers 404. The first read past the deadline appends a `review_expired` audit entry
  (`decision_audit_id`, `review_deadline`, `outcome: deny`, `reason_code:
  PIX_REVIEW_EXPIRED`). Its id is derived from the decision's (UUIDv5), so concurrent first
  reads record it once: the second write is refused as a duplicate and ignored. Without a
  review store the endpoint answers 503 `REVIEW_STATUS_UNAVAILABLE`.
- The queue (`ReviewStore.pending(now=...)`) lists cases with a live deadline first, earliest
  first, then the rest oldest first. `review queue` and `/inspect` show the deadline.

Step 3: the queue sizing, `python -m orchestrator.cli review-load` (report in
`docs/backtests/2026-12-17-review-queue.md`).
- The backtester takes an `observer` that sees every replayed decision (it changes nothing).
  `ReviewLoadCollector` keeps one candidate's cases that end with a person. A held Pix is a
  Pix in `manual_review`; the others (credit, profile change, failed bureau selfies) have no
  deadline.
- By Brasília hour: held Pix per day, the busiest day, and the analysts Erlang C
  (`domain/queue_sizing.py`) asks for to decide `--service-level` (95%) of them by the
  deadline, at a mean `--handle-minutes` (10) per case.
- Erlang C assumes steady random arrivals, but a mule account sends several Pix in minutes.
  So the real arrivals are also replayed through 1, 2, ... analysts on duty around the clock
  (`replay_queue`: each case takes exactly the handling time, earliest deadline first, a case
  that can no longer be met is skipped), counting the held Pix that would expire, legitimate
  customers among them.
- The handling time and the service level are assumptions to confirm with operations: the
  report shows them in its header.

## Consequences
+ The customer and the consumer know when a held Pix will be settled, one way or the other.
+ The deadline follows the regulator's window, so holding is within what a Pix allows.
− An analyst has 30 to 60 minutes per held Pix, night included: the queue needs staff at the
  hours mule accounts act (step 3 sizes it).
− Configured, not versioned with the policy: a change is visible in the audit (each decision
  records its deadline), not in the policy diff.

## Alternatives
- A single deadline, or one per policy version: simpler, or versioned, but further from the
  regulator's day and night windows.
- Release on expiry: fails open and favors the mule account. Rejected.
- A background job that records expiries: works without reads, but is one more moving part.
