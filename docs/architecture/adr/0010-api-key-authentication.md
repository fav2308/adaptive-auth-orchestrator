# ADR-0010: Per-consumer API keys; the credential decides the consumer
**Status:** Accepted · **Date:** 2026-12-16

## Context
In Phase 1 the consumer was whatever the request declared, so any caller could charge another
cost center. ADR-0003 attributes cost to the triggering consumer, which only holds if the
consumer is authenticated. The product owner included API auth in Phase 2 (decision E).

## Decision
1. **One or more API keys per consumer**, sent as `Authorization: Bearer aao_<key_id>_<secret>`.
   `key_id` (8–16 chars) is public and used for lookup, listing and revocation; the secret has
   48 random hex characters.
2. **Only the SHA-256 of the key is stored** (`api_key`). A slow hash is unnecessary because the
   secret is long and random. Comparison uses `hmac.compare_digest`. The CLI prints a new key
   **once**.
3. **The key decides the consumer.** `consumer_id` in a request is optional; if sent and different,
   the answer is **403 `CONSUMER_MISMATCH`**. `cost_center` and `business_unit` are still
   validated against the registry (403 `COST_CENTER_MISMATCH`, …).
4. **One answer for every failure:** missing, malformed, unknown or revoked key → **401
   `UNAUTHENTICATED`** with `WWW-Authenticate: Bearer`, so the response reveals nothing.
5. **Revocation is an append-only fact** (`api_key_revocation`) and takes effect within one
   refresh interval (ADR-0009).
6. **Demo keys are public and SYNTHETIC** (`demo_profiles.py`). The in-memory runtime accepts
   them; in Postgres, `apikeys seed-demo` refuses unless `AAO_ENVIRONMENT=local`.

## Consequences
+ Cost attribution (ADR-0003) and challenge ownership (ADR-0008) now rest on a credential.
+ Showback (ADR-0012) can be scoped by the key with no parameter to forge.
− Keys are bearer tokens: anyone holding one acts as the consumer until it is revoked. mTLS or
  OAuth client credentials are options for production.
− gitleaks flags literal `Authorization: Bearer` values in `curl` examples, even for the demo
  keys. Docs pass the key through a variable; one historical occurrence is listed in
  `.gitleaksignore` by fingerprint, with no global allowlist.

## Alternatives
- OAuth2 client credentials: the better long-term answer, but needs an identity provider the
  prototype does not have.
- bcrypt/argon2 for key hashes: designed for low-entropy passwords; adds latency for no gain with
  random 192-bit secrets.
