# ADR-0051: CPF sealed with a blind index, to find a customer's cases
**Status:** Accepted · **Date:** 2026-12-19

## Context
In Brazil an analyst looks a customer up by CPF, not by a case id. Until now the orchestrator
never received a CPF: decisions carry a pseudonymous `subject_id`, and the dashboard does not
even show that (ADR-0044). The product owner chose to **store the CPF, encrypted**, over two
alternatives:
- a keyed hash only, which would need consumers to derive `subject_id` from the CPF;
- faking it in the demo.

Search must accept the CPF **and** the case id (step C2). This ADR covers how the CPF is
received and kept (step C1).

## Decision
1. **Optional `customer_document` on `POST /v1/decisions`.**
   - It takes digits or the `000.000.000-00` layout.
   - It is validated by its check digits, and a CPF of one repeated digit is refused. A bad
     CPF answers `422 INVALID_CUSTOMER_DOCUMENT` **before anything is decided**.
   - It never enters the domain event. So it is not in:
     - the decision, the audit trail or the idempotency fingerprint;
     - the lake, the agents or the traces.
   - Its type is `SecretStr`, and a 422 never echoes the value.
   - The link is written **after** the decision, and outside its p95 budget. If writing it
     fails, the request answers an error. A retry with the same `Idempotency-Key` replays the
     decision and writes the link.
   - Another CPF for the same `event_id` answers `409 CUSTOMER_DOCUMENT_CONFLICT`.
2. **Table `customer_identity`, append-only (migration 0019).** One row per decision, with:
   - `event_id` (PK), `consumer_id`, `subject_id`;
   - `cpf_index`: HMAC-SHA256 of the digits, hex;
   - `key_id`;
   - `cpf_sealed`: a 12-byte nonce plus the AES-256-GCM ciphertext. The associated data is
     `consumer_id` and `subject_id`, so a sealed value cannot be moved to another row;
   - `recorded_at`.

   Update, delete and truncate are refused by trigger, like every fact table.
3. **Two kinds of key, in the server's environment only.**
   - **Encryption keys:** `AAO_PII_ENCRYPTION_KEYS=id:base64[,id:base64...]`, 32 bytes each.
     The first one seals, and any of them can open. To rotate, put a new key first and keep
     the old one.
   - **Index key:** `AAO_PII_INDEX_KEY`, 32 bytes, which must differ from the encryption keys.
     It cannot be rotated in place: changing it means re-indexing every row, which is not
     built.
   - **Where they are required:** outside `AAO_ENVIRONMENT=local` the API refuses to start
     without both keys. Locally, fixed SYNTHETIC keys (public, id `local-synthetic`) are used.
   - **Tooling:** `python -m orchestrator.cli pii-key` prints a new key. The self-hosted
     compose requires both keys, and the runbook says how to back them up and rotate them.
4. **Shown to people only masked:** `***.456.789-**`. Nobody sees the full CPF in the
   dashboard. To check a CPF, the analyst types the one they already have.

5. **Search: `POST /ops/search`, analysts only (step C2).**
   - **The request:** the query goes in the body (`SecretStr`), never in the URL, so no
     access log sees a CPF. A 422 never echoes it.
   - **A CPF**, shaped `000.000.000-00` or 11 digits:
     - With valid check digits, the search returns the decisions of every customer linked
       to it, any consumer, newest first. The CPF comes back masked, with how many customers
       it matched.
     - With wrong check digits, the result is `invalid_cpf` and nothing is searched.
   - **A case id**, full or at least its first 4 hex digits, returns that decision.
     Anything else is `unrecognized`.
   - **Each hit** is the explorer's decision row (ADR-0045), plus `pending_review`: whether
     the case is in the queue now. It carries no subject or device id.
   - **Every CPF search appends a `customer_search` audit entry**, found or not. It records
     `operator_id`, the blind index, the customers matched and the hits, never the CPF.
     This is the LGPD record of who looked a customer up. A case-id search is not personal
     data and is not audited.

## Consequences
- The orchestrator now holds personal data. The risk is bounded:
  - it holds the CPF only, sealed;
  - it is searchable only by exact match, through the index;
  - it is readable only by a process that has the keys;
  - no CPF exists in the repository: tests and demos use `synthetic_cpf`.
- A database dump without its keys holds no readable CPF and allows no search. Losing the
  keys loses the CPFs, but not the decisions.
- **Open: erasure requests (LGPD).** They conflict with append-only rows. The proposal is
  crypto-shredding with a key per customer, in its own step, when the product owner asks.
- A blind index lets the audit trail tell which searches looked up the same CPF, without
  being able to say which CPF it was.
- **Dashboard (step C3).**
  - For the analyst, Ctrl+K takes a CPF or a case id. Digits are shown as
    `000.000.000-00` while typing, and an id with letters is left as typed.
  - The search runs in a server action, with the CPF in its body. Only the masked CPF goes
    back to the browser.
  - The customer's decisions are listed under "This customer's cases". A held case opens on
    the desk, a decided one on its trace.
  - `GET /ops/reviews/{event_id}` returns `masked_cpf`, the case's CPF as people see it. The
    case shows it as a chip. Reading a case is not a search, so it is not audited.
