# ADR-0038: Operator access for the dashboard: keys with a role, separate from consumers
**Status:** Accepted · **Date:** 2026-12-17

## Context
Phase 4 adds a dashboard for two kinds of people: fraud analysts who work the manual review queue,
and FinOps people who read spend for **every** cost center. Neither is a consumer. A consumer key
(`aao_...`, ADR-0010) identifies a system that asks for decisions and sees only its own cost
center. An analyst's verdict must record **who** decided. The product owner chose no login in
v0.1 (decision A(i)): the dashboard holds one operator key on its server, one role per instance.

## Decision
1. **Operator keys are a separate credential**: format `aaop_<key_id>_<secret>`. A consumer key
   never opens `/ops`, and an operator key never calls `/v1` (both answer 401). Only
   `sha256(key)` is stored, compared with `hmac.compare_digest`, as for consumer keys.
2. **Two roles**: `analyst` (review queue: read cases, ask for an agent opinion, record a
   verdict) and `finops` (showback, budgets and LLM cost of every cost center). A route states
   its roles with `require_role(...)`. A valid key with the wrong role gets **403 `FORBIDDEN`**;
   a missing, malformed, unknown or revoked key gets **401 `UNAUTHENTICATED`**.
3. **Append-only storage** (migration 0016): `operator_key` (`key_id`, `operator_id`, `role`,
   `key_hash`, `created_at`, `approved_by`) and `operator_key_revocation`, both guarded by the
   `forbid_mutation()` triggers. Roles are checked by a database constraint too.
4. **Lifecycle in the CLI** with `--approved-by`, as for every other catalog (ADR-0009):
   `operators create|revoke|list|seed-demo`. Keys are served from an in-memory snapshot
   refreshed every `AAO_CATALOG_REFRESH_SECONDS`; an empty store does not block startup (every
   `/ops` call is then 401).
5. **SYNTHETIC demo keys**, one per role (`analyst-demo`, `finops-demo`), are public in
   `adapters/demo_profiles.py`. They are used in memory mode and loaded into Postgres only with
   `operators seed-demo` and `AAO_ENVIRONMENT=local`.
6. **Who acted is recorded**: write endpoints record the `operator_id` of the key, never a name
   sent in the body.

## Consequences
+ Consumers keep their isolation (decision E): only an operator key with role `finops` sees
  every cost center.
+ Verdicts are attributable to a person, with a revocable credential.
− No login, sessions or SSO in v0.1: whoever reaches a dashboard instance acts as its key. The
  dashboard must therefore stay on a private network. Login is revisited after v0.1.
− One role per key: a person with both duties holds two keys.
