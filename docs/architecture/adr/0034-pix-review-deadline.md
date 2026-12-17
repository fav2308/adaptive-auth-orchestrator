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
Step 1 (this change):
- `domain/pix_review.py` is pure: `PixReviewDeadline` (minutes by day and at night, the hours
  where the day starts and the night starts) and `review_deadline(rule, held_at)`.
- Only a Pix sent to manual review gets a deadline (`needs_deadline`). Today that happens only
  through the new-account limit: the Pix bands and fail-safe deny, never review.
- The decision returns `review_deadline` (ISO 8601) and records it in the `decision` audit
  entry. The shadow policy gets none: it holds nothing.

Steps 2 and 3 (next changes): the status, the expiry and the endpoint (B to E), then the
queue sizing by hour from the lake.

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
