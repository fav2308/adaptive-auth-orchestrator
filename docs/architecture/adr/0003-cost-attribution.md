# ADR-0003: Cost attribution to the triggering consumer
**Status:** Accepted · **Date:** 2026-12-15

## Context
Authentication factors and enrichment providers have per-call costs. Concentrating them in the
orchestrator's cost center hides who drives spend and prevents chargeback.

## Decision
1. Every request must include `consumer_id`, `cost_center`, `business_unit`, `use_case`;
   validated against the `consumer` registry. Invalid → rejected.
2. Every billable call (factor attempt or enrichment) writes an append-only `cost_event` with the
   unit cost **frozen at write time** and a `price_version`.
3. Shared enrichment (e.g., device lookup reused shortly after) is **attributed to the consumer
   that triggered the query**. Reuse by others is free in v1.
4. Showback by cost center × use case × factor, with reconciliation against orchestrator totals
   and, in production, provider invoices.

## Consequences
+ Simple, auditable, no allocation disputes in v1.
− Can penalize the "first" consumer; mitigated by caching policy and a future proportional split.

## Alternatives
Proportional split among beneficiaries (deferred: more complexity; to be a future ADR).
