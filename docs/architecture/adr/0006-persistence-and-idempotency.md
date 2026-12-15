# ADR-0006: Append-only persistence and idempotency
**Status:** Proposed (Phase 1) · **Date:** 2026-12-15

## Context
CLAUDE.md rules 4, 5 and 6 require append-only cost and audit facts and idempotent
state-changing endpoints. The decision must stay within p95 ≤ 300 ms.

## Decision
1. **Append-only in the database.** `cost_event` and `audit_event` have triggers that reject
   `UPDATE`, `DELETE` and `TRUNCATE`. The ports expose only append and read operations.
2. **Hash-chained audit.** Each entry stores `hash_prev` and
   `hash = sha256(canonical JSON with sorted keys, timestamp normalized to UTC)`.
   `verify_chain` detects an edited, deleted or reordered entry. A new entry takes the next
   `sequence` under `pg_advisory_xact_lock`, so concurrent writers (even across processes)
   keep the chain valid. This serializes audit writes. That is acceptable at prototype volume
   and should be revisited with partitioned chains (for example, per day) at scale.
3. **One transaction per decision.** The `DecisionJournal` port writes the decision's cost events
   and its audit entry atomically.
4. **Idempotency in Redis.** The key is `(consumer_id, Idempotency-Key)`, so consumers never
   collide. Each operation is one Lua script:
   - `reserve` stores the request fingerprint (sha256 of canonical JSON) with a TTL (24h)
   - the same request replays the stored response (`Idempotent-Replayed: true`), with no new
     cost, audit entry or provider call
   - a different request gets **422** (`IDEMPOTENCY_KEY_REUSED`)
   - a request still in progress gets **409** (`IDEMPOTENCY_REQUEST_IN_PROGRESS`)
   - a failed operation releases the key so the client can retry
5. **Backends are configurable.** `AAO_STORAGE_BACKEND` and `AAO_IDEMPOTENCY_BACKEND` choose
   `memory` (unit tests, local runs) or `postgres` / `redis` (compose, production). The
   migrations ship inside the package and run with `python -m orchestrator.infra.migrate`.

## Consequences
+ Tampering is blocked by the database and detectable by verification.
+ Costs and audit can never diverge for a decision.
− The Redis idempotency record and the Postgres journal are not one transaction. If Redis
  fails after the journal commits, a retry is rejected as in progress or reprocessed after the
  TTL. The response would be the same, but enrichment cost would be billed twice. A later step
  can key cost events by `(event_id, item)` to make that retry idempotent in the database too.

## Alternatives
- Idempotency table in Postgres, in the same transaction: stronger, but adds write load and
  latency to the critical path. Redis was already chosen for online state (ADR-0001).
- Ledger database / WORM storage for audit: deferred to production hardening.
