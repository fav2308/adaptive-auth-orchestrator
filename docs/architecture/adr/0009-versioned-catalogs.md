# ADR-0009: Versioned catalogs as reviewed files, served from memory
**Status:** Accepted · **Date:** 2026-12-16

## Context
Prices, consumers, API keys and policies change over time, and those changes must be reviewed and
attributable. The product owner chose versioned files plus a CLI with `approved_by`, and no admin
API in Phase 2 (decision D). The decision's critical path must not wait on the database for
reference data (p95 ≤ 300 ms).

## Decision
1. **Files in the repository are the source of change.** They live under
   `src/orchestrator/catalogs/` (`prices/`, `consumers/`, `policies/`), are reviewed like code and
   ship in the wheel. They are loaded with `python -m orchestrator.cli <group> load|seed
   --approved-by <name>`. Numbers are parsed as `Decimal`.
2. **Postgres keeps every version, append-only** (migrations 0003–0006):
   - **Prices** (`price_entry`): `price_for(item, provider, at)` uses the latest `valid_from ≤ at`.
     A new version must start later than the current one, and **not before the moment it is
     loaded** for an item that already has a price: instants already billed never get a new
     price. An item priced for the first time may start in the past. A version label is
     immutable, and an identical reload is a no-op.
   - **Consumers** (`consumer_version`): a changed consumer gets version n+1. Policy overrides are
     **stricter only** (`min_assurance`, `deny_from_score`), applied after the policy and before
     the security floor, with reason `CONSUMER_POLICY_APPLIED`. The audit entry records
     `consumer_version`.
   - **API keys** and **policies**: see ADR-0010 and ADR-0011.
3. **Loads are serialized** with a transaction-scoped advisory lock per catalog, so concurrent
   loaders never number versions twice.
4. **Served from in-memory snapshots** refreshed every `AAO_CATALOG_REFRESH_SECONDS` (30 s). A
   failed refresh keeps the last good snapshot. Startup **fails fast** if the price catalog or the
   consumer registry is empty, or if no policy is active. An empty key store is allowed: every
   call is then rejected.

## Consequences
+ Every change has a reviewer, a version and a date; costs and decisions point to the version
  they used (`price_version`, `consumer_version`, `policy_version`).
+ The critical path reads reference data from memory only.
− A change takes up to one refresh interval to reach every process. That is acceptable for
  prices, registry changes, revocations and activations; a shorter interval is a setting.
− There is no self-service UI; that is deliberate for Phase 2 and revisited with the Phase 4
  dashboard.

## Alternatives
- An admin API: rejected for Phase 2 (decision D); review happens in pull requests.
- Reading the database on each decision: simpler consistency, but adds latency and a hard
  dependency to the critical path.
- Files only, without Postgres: loses history across deployments and the `approved_by` trail.

## Lesson
The first price file lived under `orchestrator/data/`, which the repository's `.gitignore` excluded
(`data/` is meant for the future lake). Tests passed locally, but CI failed because the file was
neither committed nor in the wheel. Catalog files moved to `catalogs/`, and the wheel contents are
now checked in each PR that adds one.
