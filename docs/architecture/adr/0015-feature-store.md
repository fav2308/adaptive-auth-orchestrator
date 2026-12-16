# ADR-0015: Behavioral feature store (lake → Redis), versioned and point-in-time
**Status:** Accepted · **Date:** 2026-12-16

## Context
PRD §5 lists "behavioral features from the lake" as a signal. The decision path has a p95 budget
of 300 ms (ADR-0002), so features must be computed offline and read online with one key lookup.
Step 4 will feed them to a scorer v2 in **shadow** only (PO decision Q6).

## Decision
1. **Versioned set `features-v1`** (`domain/features.py`). Every value carries
   `feature_set_version` and `as_of`, so a decision can record exactly what it saw.
   - Subject: `events_24h/7d/30d`, `distinct_devices_30d`, `new_devices_7d`, `pix_count_24h`,
     `pix_total_24h_brl`, `pix_count_90d`, `pix_p95_90d_brl` (nearest-rank, an observed amount),
     `profile_changes_7d`, `credit_requests_7d`, `last_event_at`.
   - Device: `events_24h`, `distinct_subjects_30d` (device farms), `credit_requests_7d`,
     `first_seen_at`.
   A change of definition is a new version, never an edit of `features-v1`.
2. **Point in time**: windows read only events in `[as_of - 90 days, as_of)`. Nothing at or after
   `as_of` is visible, so the same code can later compute features as of any past instant without
   look-ahead (backtest, step 5).
3. **Source**: every event table of the lake that exists: SYNTHETIC `auth_events` (ADR-0013) and
   exported `decisions` (ADR-0014), which share their columns. **`label_*` columns are never
   read** (tested).
4. **Computation**: one DuckDB query per kind (`adapters/lake_features.py`); a test recomputes
   every feature in plain Python and compares, subject by subject.
5. **Storage**: port `FeatureStore` (read) / `FeatureWriter` (load); adapters Redis and memory.
   Redis keys `aao:features:<version>:subject|device:<id>`, JSON, TTL `AAO_FEATURE_TTL_HOURS`
   (default 72). A new version never reads another's keys. Loads are pipelined in batches of
   1,000.
6. **Unknown is not safe**: a missing, expired or unreadable value is `None` = unknown. The
   consumer (scorer v2, step 4) must treat unknown as missing information, like a provider
   outage (rule 7), never as "no risk".
7. **CLI**: `features materialize [--lake --as-of]`, `features get subject|device <id>`;
   `make features`.

## Consequences
+ Online read is one `GET` per key; materializing the default lake (50,178 subjects, 67,517
  devices) takes about 6 s.
+ Building it exposed an unrealistic synthetic user (15,000 events, 286 devices in 90 days):
  the generator is now `synthetic-lake-v2` (activity cap, fewer legitimate phone changes).
− Loads overwrite key by key: during a load, readers may see some values from the previous
  `as_of`. Each value states its own `as_of`, and values of subjects that left the lookback
  disappear only when their TTL expires. A generation pointer (atomic switch) can come later if
  needed.
− Features are as fresh as the last materialization (batch). Streaming updates are a later step.

## Alternatives
- Compute features at decision time from Postgres: too slow for the 300 ms p95 and it couples
  the decision to analytics queries.
- Feast or another feature platform: more moving parts than the prototype needs; the port keeps
  that option open.
