# Data Model (v0.2)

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
    price_catalog ||--o{ cost_event : prices
    consumer ||--o{ cost_event : "pays (triggered)"
    auth_event ||--o{ audit_event : logs
```

| Table | Key fields |
|---|---|
| `consumer` | `consumer_id`, `cost_center`, `business_unit`, `allowed_use_cases`, `monthly_budget_brl`, `policy_overrides` |
| `subject` | pseudonymous id, KYC status (no raw PII) |
| `device` | `device_id`, trust attributes from fingerprint provider |
| `auth_event` | `event_id`, `idempotency_key`, `use_case`, `channel`, `value_brl`, `consumer_id`, `cost_center`, `business_unit`, `timestamp` |
| `risk_assessment` | `score`, `confidence`, `reason_codes[]`, `signals_snapshot`, `scorer_version` |
| `policy_version` | `version`, `rules`, `status` (draft/shadow/active), `approved_by` |
| `decision` | `outcome` (allow/step_up/deny/review), `required_assurance`, `selected_factor`, `policy_version` |
| `challenge` | `challenge_id`, `factor_type`, `status` |
| `factor_attempt` | `factor_type`, `provider`, `outcome`, `billable`, `unit_cost_brl`, `cost_brl`, `price_version` |
| `price_catalog` | `price_version`, `item`, `provider`, `unit_cost_brl`, `valid_from` |
| `cost_event` | `cost_event_id`, `consumer_id`, `cost_center`, `business_unit`, `use_case`, `category` (factor/enrichment), `item`, `provider`, `quantity`, `unit_cost_brl`, `cost_brl`, `price_version`, `triggered_by_event_id`, `timestamp` |
| `audit_event` | `sequence`, `audit_id`, `event_id`, `type`, `payload` (JSONB), `hash_prev`, `hash` (hash chain, ADR-0006), `timestamp` |

Rules: money is `NUMERIC(12,4)` BRL; prices frozen in `cost_event`; `cost_event` for shared
enrichment is written once, to the consumer that triggered the call (ADR-0003).

## Implementation status (Phase 1)
| Table | Where |
|---|---|
| `cost_event`, `audit_event` | Postgres (Alembic `0001`), append-only enforced by triggers |
| `risk_assessment`, `decision`, `auth_event` | Stored inside the `decision` audit entry payload (reproducible) |
| `consumer`, `price_catalog`, `policy_version` | Code/in-memory in Phase 1; Postgres in Phase 2 |
| `subject`, `device`, `challenge`, `factor_attempt` | Phase 2 |
| idempotency keys | Redis, TTL 24h (ADR-0006) |
