# Architecture Overview

## Context
```mermaid
flowchart LR
    C[Consumers<br/>login / pix / credit / profile] -->|event + consumption context| API[Orchestrator API]
    API --> ENR[Enrichment]
    ENR --> DEV[Device fingerprint]
    ENR --> BUR[Bureaus / KYC]
    ENR --> FS[(Feature store<br/>Redis)]
    API --> SC[Risk scorer]
    SC --> POL[Policy engine<br/>versioned]
    POL --> SEL[Factor selector<br/>assurance x cost x friction]
    SEL --> FAC[Factors<br/>password / OTP / face]
    API --> DB[(Postgres<br/>decisions, audit, cost_event)]
    DB --> LAKE[(Lake<br/>Parquet / DuckDB)]
    LAKE --> FS
    LAKE --> AG[Out-of-band agents<br/>LangGraph + Claude]
    AG --> ANA[Analysts / FinOps]
```

## Decision flow (critical path, deterministic)
```mermaid
sequenceDiagram
    participant C as Consumer
    participant A as API
    participant E as Enrichment
    participant S as Scorer
    participant P as Policy
    participant F as Factor selector
    participant D as Postgres
    C->>A: POST /decisions (idempotency-key, consumer ctx)
    A->>A: API key → consumer; validate context (ADR-0010)
    A->>E: parallel calls (timeout each)
    E-->>A: signals + confidence + cost_events
    A->>S: features
    S-->>A: score + reason codes
    A->>P: score, use_case, value, confidence
    P-->>A: allow | step_up | deny | review
    A->>F: required assurance level
    F-->>A: cheapest factor meeting level
    A->>A: shadow policy (audit only, ADR-0011)
    A->>D: audit_event + cost_events (+ budget check) + challenge, one transaction
    A-->>C: decision (+ challenge_id on step_up)
```

## Step-up challenge (after the decision, outside the 300 ms budget)
```mermaid
sequenceDiagram
    participant C as Consumer app
    participant A as API
    participant P as Factor provider
    participant D as Postgres
    C->>A: POST /v1/challenges/{id}/dispatch (OTP only)
    A->>P: send code (timeout)
    P-->>A: sent | failed → fallback to next cheapest factor
    A->>D: factor_attempt + cost_event (if sent) + audit_event
    C->>A: POST /v1/challenges/{id}/attempts (answer, never stored)
    A->>P: verify
    P-->>A: passed | rejected | provider error (not counted)
    A->>D: factor_attempt (+ cost_event for biometrics) + audit_event
    A-->>C: status, final outcome (allow, or fail-safe deny / manual_review)
```
See ADR-0008. Reference data (prices, consumers, keys, policies) comes from in-memory snapshots
(ADR-0009); budgets are checked in the journal transaction and never change a decision (ADR-0012).

## Layers
`api` (thin) → `application` (use cases: enrichment, decision service, idempotency) →
`domain` (pure: scoring, policy, selection) → `ports` (interfaces) →
`adapters` (simulators / real / Postgres / Redis) → `infra` (db schema, migrations).
`bootstrap.py` is the composition root (ADR-0005).

## Fail-safe matrix (v1 target)
| Use case | Provider failure behavior |
|---|---|
| login | degrade: raise friction (OTP/biometrics), never silently allow high-risk |
| pix (low value) | step-up with available factor |
| pix (high value) | deny / manual review |
| credit_request | manual review |
| profile_change | step-up with strongest available factor |

## Out-of-band agents
Decision explainer, case review (human-in-the-loop), policy optimizer (backtest + approval),
pattern investigator. They read from the lake/audit trail and never block a decision.
