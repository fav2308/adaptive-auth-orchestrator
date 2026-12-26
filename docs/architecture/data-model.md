# Data Model (v0.3)

All tables that record facts are **append-only**.

```mermaid
erDiagram
    consumer ||--o{ auth_event : triggers
    subject ||--o{ auth_event : "is subject of"
    device ||--o{ auth_event : "used in"
    auth_event ||--|| risk_assessment : has
    auth_event ||--|| decision : results_in
    policy_version ||--o{ decision : applied
    decision ||--o{ challenge : may_create
    challenge ||--o{ factor_attempt : has
    challenge ||--o{ otp_suspension_event : "may suspend or restore OTP"
    price_catalog ||--o{ cost_event : prices
    consumer ||--o{ cost_event : "pays (triggered)"
    auth_event ||--o{ audit_event : logs
    policy_version ||--o{ policy_transition : "status from"
    consumer ||--o{ api_key : authenticates
    api_key ||--o| api_key_revocation : "revoked by"
    operator_key ||--o| operator_key_revocation : "revoked by"
    cost_event }o--o{ budget_alert : "crosses threshold"
```

| Table | Key fields |
|---|---|
| `consumer_version` | `consumer_id`, `version`, `cost_center`, `business_unit`, `allowed_use_cases`, `monthly_budget_brl`, `active`, `policy_overrides` (stricter only), `demo` (SYNTHETIC demo consumer, default false; ADR-0052), `approved_by`, `loaded_at` |
| `api_key` | `key_id`, `consumer_id`, `key_hash` (SHA-256 only), `created_at`, `approved_by` |
| `api_key_revocation` | `key_id`, `revoked_at`, `revoked_by` |
| `operator_key` | `key_id`, `operator_id`, `role` (analyst/finops), `key_hash` (SHA-256 only), `created_at`, `approved_by`; dashboard operators, not consumers (ADR-0038) |
| `operator_key_revocation` | `key_id`, `revoked_at`, `revoked_by` |
| `subject` | pseudonymous id, KYC status (no raw PII) |
| `device` | `device_id`, trust attributes from fingerprint provider |
| `auth_event` | `event_id`, `idempotency_key`, `use_case`, `channel`, `value_brl`, `consumer_id`, `cost_center`, `business_unit`, `timestamp` |
| `risk_assessment` | `score`, `confidence`, `reason_codes[]`, `signals_snapshot`, `scorer_version` |
| `policy_version` | `version`, `document` (JSONB), `content_sha256`, `registered_by`, `registered_at` (immutable) |
| `policy_transition` | `seq`, `version`, `from_status`, `to_status` (draft/shadow/active/retired), `approved_by`, `changed_at` |
| `decision` | `outcome` (allow/step_up/deny/review), `required_assurance`, `selected_factor`, `policy_version`, shadow result |
| `challenge` | `challenge_id`, `event_id` (indexed, not unique: one challenge per decision), consumption context, `subject_id`, `required_assurance`, `initial_factor`, `created_at`, `expires_at`, `max_attempts`, `max_dispatches` (immutable) |
| `factor_attempt` | `challenge_id`, `seq`, `kind` (dispatch/verify/fallback), `factor` (`face_bureau_match` for the bureau selfie, ADR-0031), `result`, `occurred_at`, `provider_reference` (never the answer), provider call (`provider`, `provider_status`, `latency_ms`; together or all `NULL`, never on a fallback; ADR-0030). A bureau selfie's `challenge_verify` audit entry adds `other_identities` (a count) and, on a pass, `face_enrollment` (`FACE_ENROLLED_BY_BUREAU` or `FACE_ENROLLMENT_FAILED`) |
| `otp_suspension_event` | `suspension_event_id`, `subject_id`, `kind` (suspended/restored), `challenge_id` (face challenge) or `reviewer` (manual restore, never a suspension), `event_id`, `occurred_at`; the latest row per subject is its OTP state, it never expires (ADR-0027) |
| `price_entry` | `price_version`, `item`, `provider`, `unit_cost_brl`, `valid_from`, `approved_by`, `loaded_at` |
| `cost_event` | `cost_event_id`, `consumer_id`, `cost_center`, `business_unit`, `use_case`, `category` (factor/enrichment), `item`, `provider`, `quantity`, `unit_cost_brl`, `cost_brl`, `price_version`, `triggered_by_event_id`, `timestamp`, `over_budget` |
| `budget_alert` | `alert_id`, `cost_center`, `period` (YYYY-MM, Brasília), `threshold_pct` (80/100), `budget_brl`, `spent_brl`, `triggered_by_event_id`, `raised_at`; unique per cost center, period and threshold |
| `budget_spend` | `seq`, `cost_center`, `period`, `spent_brl` (month-to-date after a write), `recorded_at`; the latest row per cost center and period is current |
| `audit_event` | `sequence`, `audit_id`, `event_id`, `type`, `payload` (JSONB), `hash_prev`, `hash` (hash chain, ADR-0006), `timestamp` |

Rules: money is `NUMERIC(12,4)` BRL; prices frozen in `cost_event`; `cost_event` for shared
enrichment is written once, to the consumer that triggered the call (ADR-0003).

## Implementation status (Phase 2)
| Table | Where |
|---|---|
| `cost_event`, `audit_event` | Postgres `0001`; `over_budget` added in `0007` |
| `challenge`, `factor_attempt` | Postgres `0002` (ADR-0008); `event_id` no longer unique in `0008`; provider call columns in `0014` (ADR-0030) |
| `price_entry` | Postgres `0003` (ADR-0009) |
| `otp_suspension_event` | Postgres `0013` (ADR-0027) |
| `consumer_version` | Postgres `0004` (ADR-0009); `demo` added in `0020` (ADR-0052, existing rows read as false) |
| `api_key`, `api_key_revocation` | Postgres `0005` (ADR-0010) |
| `operator_key`, `operator_key_revocation` | Postgres `0016` (ADR-0038) |
| `policy_version`, `policy_transition` | Postgres `0006` (ADR-0011) |
| `budget_alert` | Postgres `0007` (ADR-0012) |
| `budget_spend` | Postgres `0009` (ADR-0012) |
| `risk_assessment`, `decision`, `auth_event` | Inside the `decision` audit entry payload (reproducible), with `consumer_version`, `shadow`, `shadow_score` (scorer v2, ADR-0016; `rules-v4` since ADR-0052 step 5.2b, with an `app_rules` part: `weights` = `provisional`/`approved`, `cadence_z` rounded to 0.1, the event's typing `sample_size`, `baseline_count`, `baseline_available`, `pix_count_1h`, `reason_codes`; never the cadence means), `sim_check` (ADR-0026), `otp_suspended`, `face_enrollment` (ADR-0027; `bureau_checked_at`, ADR-0031), `face_instead_of_review` and `bureau_selfie` (ADR-0031, only under a policy with the rule), `face_onboarding` (ADR-0032), `pix_limit` (ADR-0028), `review_deadline` (ADR-0034, a held Pix only), `app_signals` (ADR-0052, only when the request sent them: `schema_version`, `source` = `device`/`scenario`, `scenario`, and since step 5.8b `sections`: `device`/`location`/`network`/`typing`/`touch` = `present` or null, `location_permission`, `network_kind`; never the cadence, the geohash or the Wi-Fi hash), `demo_directive` (ADR-0052 step 5.3, only when a demo scenario's directive applied: `location_mismatch`, `sim_changed_days_ago`) and `budget` sections |
| `subject`, `device` | Simulators only (synthetic profiles); real providers later |
| idempotency keys | Redis, TTL 24h (ADR-0006) |
| rolling Pix volume | Redis sorted set per subject (`aao:pix-volume:<subject_id>`, member `<event_id>|<value>`, 7-day retention), Pix allowed or stepped up (ADR-0028); not a fact table: the decision's audit entry keeps `pix_limit`. Scorer v4 also reads its count in the last hour (`PIX_VELOCITY_1H`, ADR-0052) |
| typing cadence baseline | Redis, layout `cadence-v2`, per customer and field: sorted set `aao:baseline:cadence-v2:<subject_id>:<field>` of event ids (one event = one sample) and hash `...:means` (event id → `interval_mean_ms`); newest 20 kept, both keys expire after 90 days idle. A step-up's sample waits in `aao:baseline:cadence-v2:held:<challenge_id>` until that challenge passes (refused after its expiry) and is listed in `aao:baseline:cadence-v2:held-index:<subject_id>`, both expiring with the challenge (ADR-0052 §4). Written in the background after the decision is recorded, under `AAO_BASELINE_TIMEOUT_MS`. Behavioral biometrics (LGPD art. 11): the only place the means live; only with `AAO_SHADOW_SCORING=true`. Fed by `source=device`, not pasted, `allow` or passed step-up; never by a deny, a review or a scenario event. Erasure: `BehaviorBaselineStore.erase(subject_id)` |

Every table above is **append-only**: triggers reject `UPDATE`, `DELETE` and `TRUNCATE`. Reference
data (prices, consumers, keys, policies) is read from in-memory snapshots refreshed every
`AAO_CATALOG_REFRESH_SECONDS` (ADR-0009). Transaction-scoped advisory locks: audit chain, budget
checks and challenge attempts `0x41554449`; prices `0x50524943`; consumers `0x434F4E53`; policies
`0x504F4C49`.

## Lake (Phase 3, ADR-0013)
Generated, never committed (`data/lake`, git-ignored). Parquet partitioned by `dt` (UTC date).

| Table | Key fields |
|---|---|
| `auth_events` | `event_id`, `occurred_at`, `subject_id`, `device_id`, consumption context (`consumer_id`, `cost_center`, `business_unit`, `use_case`), `channel`, `value_brl` (`DECIMAL(12,4)`), device signals (`device_trust_score`, `device_is_emulator`, `device_is_rooted`, `device_age_days`, `device_location_mismatch`), bureau signals (`bureau_kyc_status`, `bureau_fraud_flags`, `bureau_account_age_days`), event context (`network_id`, `geo_lat`, `geo_lon`; ADR-0023, `NULL` in older lakes), carrier SIM answer (`sim_days_since_change`, `sim_check_up`; ADR-0026, absent in older lakes, read as "no change"), face enrollment (`face_enrolled`; ADR-0032, absent in older lakes, read as enrolled), ground truth (`label_is_fraud`, `label_scenario`, `label_attack_id`) |

| `audit_events` | `sequence`, `audit_id`, `type`, `event_id`, `recorded_at`, `hash_prev`, `hash`, `payload` (JSON) — exported, verified (ADR-0014) |
| `decisions` | `audit_sequence`, event and context, same device, bureau and context columns as `auth_events`, `confidence`, `degraded`, `score`, `scorer_version`, `risk_reason_codes[]`, `outcome`, `required_assurance`, `selected_factor`, `policy_version`, `decision_reason_codes[]`, shadow policy columns (`shadow_policy_version`, `shadow_outcome`, `shadow_diverges`; full path, ADR-0029, `NULL` in older files: `shadow_required_assurance`, `shadow_selected_factor`, `shadow_reason_codes[]`, `shadow_divergence_kind` = `none`/`stricter`/`more_permissive`/`factor`/`error`, `shadow_error`, `shadow_estimated_factor_cost_brl`, `shadow_sim_check_status`, `shadow_pix_limit_reason`), scorer v2 columns (`shadow_scorer_version`, `shadow_features_available`, `shadow_score`, `shadow_score_reason_codes[]`, `shadow_score_outcome`, `shadow_score_required_assurance`, `shadow_score_diverges`), SIM check (`sim_check_status`, `sim_days_since_change`; `NULL` when no check ran, ADR-0026), face enrollment (`face_enrolled`, `face_bureau_checked_at`; `NULL` when no lookup ran or in older files, ADR-0031), `challenge_id`, `consumer_version`, `latency_ms`, `enrichment_cost_brl`, `estimated_factor_cost_brl`, `app_scenario` (demo scenario id of the app signals, ADR-0052; `NULL` for real events and in older files; never learned from) |
| `cost_events` | every `cost_event` column plus the `audit_sequence` that recorded it |
| `factor_attempts` | `audit_sequence`, `event_id`, `challenge_id`, `seq`, `kind`, `factor`, `result`, `occurred_at`, `provider_reference`, `provider`, `provider_status`, `latency_ms` (`NULL` in older files) |
| `provider_calls` | one row per call to a provider (ADR-0030), partitioned by `called_at`: `audit_sequence`, `event_id`, `called_at`, `source` (`decision`/`shadow`/`challenge`), `operation` (`lookup`/`dispatch`/`verify`), `provider`, `service` (SLA catalog service), `status`, `latency_ms`, consumption context (`NULL` for challenge entries written before the audit carried it) |

A missing provider shows as `NULL` signals. `label_*` columns are for backtests and evals only.
The export cursor is `_export_state.json` (last audit sequence and hash).

## Feature store (Phase 3, ADR-0015)
Redis, one JSON value per key, TTL `AAO_FEATURE_TTL_HOURS` (72 h). Missing = unknown.

| Key | Value |
|---|---|
| `aao:features:features-v2:subject:<subject_id>` | `as_of`, `events_24h`, `events_7d`, `events_30d`, `distinct_devices_30d`, `new_devices_7d`, `pix_count_24h`, `pix_total_24h_brl`, `pix_count_90d`, `pix_p95_90d_brl`, `profile_changes_7d`, `credit_requests_7d`, `last_event_at`, habitual context (ADR-0023, up to 20 each): `devices_first_seen` (`device_id`, `first_seen_at`), `networks_90d`, `places_90d` (`lat`, `lon`, 0.1°, 2+ events) |
| `aao:features:features-v2:device:<device_id>` | `as_of`, `events_24h`, `distinct_subjects_30d`, `credit_requests_7d`, `first_seen_at` |

Materialized from `auth_events` and `decisions`; `decisions` rows with `app_scenario` set (demo
scenarios, ADR-0052 §3) are skipped, so neither the store nor a backtest learns them.

## App signals (Phase 5, ADR-0052)
`app_signals` (`app-signals-v1`) is an optional object of `POST /v1/decisions`, derived on the
phone. It is never stored as sent: it is mapped into the event, then only a marker is kept.

| Field | Meaning | Kept |
|---|---|---|
| `schema_version` | `"app-signals-v1"` | audit `app_signals` |
| `source` | `device` (sensors) or `scenario` (demo panel, SYNTHETIC) | audit `app_signals` |
| `scenario` | `travel`, `new_wifi`, `sim_swap`, `pix_burst`, `new_device`; iff `source=scenario` | audit `app_signals`, lake `decisions.app_scenario`, trace `app_scenario` |
| `collected_at` | phone clock; at most 5 min before the event time and the server clock, at most 30 s after | no |
| `typing` | `field` (`password`/`pix_amount`), `sample_size` 2..256, `interval_mean_ms` and `interval_stdev_ms` 0..5000, `pasted` | `interval_mean_ms` only in the cadence baseline (Redis, 90-day idle TTL); the audit keeps results in `shadow_score.app_rules` and whether it was sent (`sections.typing`) |
| `touch` | `tap_count` 0..1000, `interval_mean_ms` and `interval_stdev_ms` 0..10000 | only whether it was sent (audit `sections.touch`) |
| `geo` | `geohash` (5 base32 chars, only when `permission=granted`), `permission` (`granted`/`denied`/`unavailable`) | the cell center becomes `location` (0.1°); the geohash is dropped; audit `sections.location` and `sections.location_permission` |
| `network` | `kind` (`wifi`/`cellular`/`offline`/`unknown`), `wifi_hash` (16 lowercase hex, only on Wi-Fi) | becomes `network_id` = `wifi:<hash>`; audit `sections.network` and `sections.network_kind` |
| `device` | `platform` (`ios`/`android`), `os_major` 7..99, `physical`, `rooted` (Android only), `app_version` (`X.Y.Z`) | only whether it was sent (audit `sections.device`) |

Every level rejects unknown fields. The idempotency fingerprint (a hash) covers the signals.
`source=scenario` is accepted only from a `demo` consumer with `AAO_DEMO_SCENARIOS=true` outside
production (`422 INVALID_APP_SIGNALS` otherwise), so no end user can opt events out of learning.

Since step 5.3 the `travel` and `sim_swap` scenarios also steer the simulators (device: location
mismatch; SIM: changed 1 day ago), only under the same guard, only to add risk, and never through
a real adapter. The simulators pin profiles for the bank's pseudonymous ids by longest prefix:
`bank-dev-*` a clean, 400-day-old device; `bank-cust-*` no SIM change; `bank-cust-5` a 10-day-old
account; `bank-cust-101`..`120` (onboarding) no enrolled face until their bureau selfie passes
(the simulator's in-process enrollment, lost on restart). The profiles match the id alone, so they
apply to any consumer that sends such an id.

## Simulated bank database (Phase 5, ADR-0052)

The Orla bank (`bank/`) has its own database `bank` (role `bank`), migrations
(`bank_sim/infra/migrations`, recorded in `bank_schema_migration`) and no table shared with the
orchestrator. SYNTHETIC data only.

| Table | Content | Append-only |
|---|---|---|
| `bank_customer` | `customer_no`, `handle`, name, synthetic CPF, phone, e-mail, `account_number`, argon2id `password_hash` (`NULL` until set after onboarding), `credit_limit_brl`, `identity_id` (onboarded customers), `created_at`, `failed_logins` (counted before each check), `locked_until` | no (password, lock) |
| `bank_binding` | `binding_id`, `customer_no`, `install_id`, `credential_hmac` (HMAC under `BANK_DEVICE_KEY` of the digest the app sends at login, never that digest; `0002`), `bound_at`, `last_seen_at`, `unbound_at`; one active binding per install | no (`unbound_at`, `last_seen_at`) |
| `bank_session` | `token_sha256` (never the token), `customer_no`, `binding_id`, `created_at` (12 h absolute lifetime), `last_seen_at` (10 min idle), `revoked_at` | no |
| `bank_pending` | an action waiting for a challenge: kind, `event_id`, `challenge_id`, `why_category`, expiry, status, the customer, identity, operation or binding it finishes, `flow_token_sha256`, `credential_hmac` (cleared when the action ends) | no (status) |
| `bank_operation` | Pix and credit: kind, `event_id` (unique; a retry answers from it), `amount_brl` (`numeric(12,2)`), details, status, `why_category`, `review_deadline`, result (`released`, `denied`, `expired`, `not_reviewed`, `insufficient_funds`, `limit_exceeded`), `review_origin` (`decision`/`challenge`; `0002`) | no (status) |
| `bank_ledger_entry` | `seq`, `entry_id`, `customer_no`, kind (`opening_credit`, `pix_out`, `pix_hold`, `pix_hold_release`, `credit_disbursement`), signed `amount_brl`, `created_at`, `operation_id`; the balance is their sum, and outstanding credit (which reduces the credit limit) the sum of `credit_disbursement` | yes (trigger) |
| `bank_login_record` | `seq`, `record_id`, `customer_no`, `occurred_at`, result (`ok`, `confirmed`, `blocked`), `binding_id`, factor, state-level `region` (from the geohash, which is not kept) | yes (trigger) |
| `bank_event_log` | demo only: `event_id`, use case, outcome, amount, `why_category`, review deadline, scenario | yes (trigger) |
| `bank_idempotency` | (scope, key): HMAC fingerprint of the request, state, `started_at` (the event time, kept on takeover), `claimed_at` (current owner, staleness runs from it; `0002`), the recorded answer (tokens are re-derived on replay, never stored) | no |

The onboarding identity pool (20 SYNTHETIC identities) is code, not a table. The app signals are
validated and forwarded, never stored by the bank.

## LLM calls (Phase 3, ADR-0018)
No new tables. An LLM call writes, in one journal unit:

| Fact | Where |
|---|---|
| Cost | `cost_event` rows with `category = 'llm'`, `item` in `llm_input_mtok` / `llm_output_mtok` / `llm_cache_read_mtok` / `llm_cache_write_mtok`, `provider` = model id, one per token kind and attempt |
| Audit | `audit_event` of type `llm_call`: purpose, models, effort, prompt SHA-256 and size, masking counts, stop reason, attempts' usage, charges, latency, error. Never the prompt or answer text |

## Agent runs (Phase 3, ADR-0019)
Two append-only tables (migration 0010, `forbid_mutation` triggers). A run is written once,
when it ends, together with its proposals and an `audit_event` of type `agent_run`, in one
transaction. Both tables hold masked data only, and never the prompt or answer text.

| Table | Columns |
|---|---|
| `agent_run` | `run_id` (PK), `agent`, `agent_version`, consumption context (`consumer_id`, `cost_center`, `business_unit`, `use_case`), `trigger` (`on_demand` / `scheduled`), `requested_by`, `subject_ref`, `started_at`, `finished_at`, `status` (`completed` / `budget_exceeded` / `refused` / `failed`), `error` (type + masked message, ≤ 300 chars), `budget` (JSONB limits), `usage` (JSONB calls and tokens), `cost_brl` NUMERIC(12,4), `steps` (JSONB: one per LLM or tool call; names, sizes, tokens, cost, stop reason) |
| `agent_proposal` | `proposal_id` (PK), `run_id` (FK), `agent`, `kind`, `subject_ref`, `summary`, `payload` (JSONB), `created_at`. Only completed runs have proposals; a proposal changes nothing by itself |

The run's LLM costs are `cost_event` rows with `triggered_by_event_id = run_id`, and its
`llm_call` audit entries use `event_id = run_id`.

Explanations (ADR-0020) are `agent_proposal` rows of kind `explanation` with
`subject_ref = 'decision:<audit_id>'`. Migration 0011 indexes `(subject_ref, kind, created_at)`
for the cache lookup.

Policy optimizer drafts (ADR-0022) are `agent_proposal` rows of kind `policy_draft` with
`subject_ref = 'policy:<base_version>:<use_case>'`. The payload holds the diff, the baseline and
candidate backtest aggregates, the gate result and the candidate policy. A candidate that passes
the gate is also registered in `policy_version` / `policy_transition` as a draft, with
`registered_by` / `approved_by` = `policy-optimizer`; it changes status only by a person.

Pattern investigator reports (ADR-0035) are `agent_proposal` rows of kind `pattern_report`
with `subject_ref = 'patterns:<use_case>:<start>:<end>'`. The payload holds the window, the
thresholds, the findings (with the examples' ids) and the hypotheses (each citing findings).
They change nothing.

## Customer identity (Phase 4, ADR-0051)
`customer_identity` is append-only (migration 0019). It holds one row per decision sent with a
`customer_document` (CPF), and the CPF is never stored in clear.

| Column | Meaning |
|---|---|
| `event_id` | PK: the decision that carried the CPF |
| `consumer_id`, `subject_id` | The consumer's pseudonymous customer |
| `cpf_index` | HMAC-SHA256 of the CPF digits under `AAO_PII_INDEX_KEY`, hex (search by equality) |
| `key_id` | The encryption key that sealed it (rotation) |
| `cpf_sealed` | Nonce + AES-256-GCM ciphertext; associated data: consumer and subject |
| `recorded_at` | When |

Indexes: `(cpf_index, recorded_at)` to search, `(consumer_id, subject_id, recorded_at)` to
show a case's masked CPF.

## Manual review (Phase 3, ADR-0021)
`review_verdict` is append-only (migration 0012). It holds one row per decision
(`decision_audit_id` UNIQUE), written with a `review_verdict` audit entry in one transaction.

| Column | Meaning |
|---|---|
| `verdict_id` | PK |
| `event_id`, `decision_audit_id`, `consumer_id` | The decision reviewed (its `manual_review` audit entry) |
| `verdict` | `fraud` / `legitimate` / `inconclusive` |
| `reviewer` | Username of the person (no e-mail) |
| `notes` | Free text, masked |
| `opinion_proposal_id`, `agent_recommendation` | The case-review opinion the reviewer saw, if any |
| `decided_at` | When |
| `late` | Recorded after the held Pix's deadline (ADR-0034, migration 0015): a label only, the Pix stayed denied |

The queue is read from `audit_event`, using the partial index `ix_audit_event_manual_review`:
cases with a live `review_deadline` first, earliest first, then the rest oldest first
(ADR-0034). The first read of a held Pix's status past its deadline appends a
`review_expired` audit entry (`decision_audit_id`, `review_deadline`, `outcome: deny`,
`reason_code: PIX_REVIEW_EXPIRED`), once per decision: its `audit_id` is a UUIDv5 of the
decision's.
The lake export writes `review_verdicts` (with `late`), with the verdict in `label_verdict` (ground truth,
hidden from agents).

