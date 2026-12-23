# Orla bank (simulated)

The backend of **Orla**, the simulated digital bank of the Phase 5 demo (ADR-0052). It is the
consumer `bank-app` of the adaptive auth orchestrator and its own service: its own package
(`bank_sim`), database (`bank`), migrations, image and tests. Its only link to the
orchestrator is HTTP (`BANK_AAO_BASE_URL` + `BANK_AAO_API_KEY`); a test fails if `bank_sim`
imports `orchestrator`.

**Everything here is SYNTHETIC.** No real person, CPF, account, credential or bank. The
passwords, OTP code and capture references below are public on purpose.

## What it does

- **Onboarding:** pick a synthetic identity from the pool (no CPF is ever typed), bind the
  install, one `profile_change` decision; the account opens only when it is allowed or the
  challenge passes (face 1:1 against the bureau selfie with `policy-v4`+).
- **Login:** handle + 4-digit password + the install's device credential, one `login`
  decision. A new install is a binding (`profile_change`), at most 2 bound installs, with a
  replace flow. Opaque session token (stored as SHA-256), 10 minutes idle and 12 hours at
  most. 3 wrong passwords lock it for 15 minutes.
- **Challenges:** relayed to the orchestrator (`/v1/challenges`); the pending action
  finishes when the challenge passes.
- **Pix:** allow, step-up, deny or review (the amount is held). No decision (orchestrator
  unreachable) is a deny. The ledger moves only on allow, a passed challenge or a released
  review.
- **Credit:** offer, simulation, then a request (`credit_request` decision). Outstanding
  credit reduces the available limit (no repayment yet, so everything disbursed counts);
  the offer shows what is left, and a request above it answers `422 CREDIT_OUT_OF_RANGE`.
- **Security center:** bound devices, recent logins (state-level region only), Pix limits.
- **`why_category`:** seven customer-safe categories, never reason codes: `new_device`,
  `new_place`, `high_value`, `recent_change`, `new_account`, `protection_mode`, and
  `security_floor` for a step-up or deny whose only reason is `SECURITY_FLOOR_APPLIED`
  (the routine floor of the event type; a binding stays `new_device`).
- **Demo mode** (`BANK_DEMO=true`, refused in production): scenario signals accepted, the
  demo OTP code returned with OTP challenges, the pickers (`/v1/customers`,
  `/v1/onboarding/identities`), `/v1/demo` and `/v1/demo/events`. `GET /v1/demo` also says
  `directives: bool`, whether the orchestrator accepts scenario events; it is the declared
  `BANK_DEMO_DIRECTIVES` (default `true`), set it to match the orchestrator's
  `AAO_DEMO_SCENARIOS` (not probed).

What the bank sends to the orchestrator: `event_id` = UUIDv5 of the `Idempotency-Key` (the
key itself is forwarded), `subject_id` = `bank-cust-<n>`, `device_id` =
`bank-dev-<HMAC of the install id>` (the orchestrator never sees an install id),
`cost_center` `CC-5500`, `business_unit` `digital-bank`, and the `app_signals` exactly as the
app sent them once they pass validation. The CPF goes only on onboarding
(`customer_document`, synthetic).

## Synthetic credentials

| What | Value |
|---|---|
| Customers (handle) | `marina`, `joao`, `ana`, `pedro`, `lucia` (`lucia` is a 10-day-old account) |
| Seeded balances / credit limits (R$) | marina 12,500.00 / 30,000.00; joao 3,200.50 / 10,000.00; ana 48,000.00 / 30,000.00; pedro 750.00 / 5,000.00; lucia 5,000.00 / 8,000.00 |
| New account (onboarding) | opening credit R$ 1,000.00 (`BANK_OPENING_BALANCE_BRL`), credit limit R$ 5,000.00 |
| Password of every seeded customer | `2468` |
| OTP code (SMS, WhatsApp) | `123456` |
| Transactional password factor | `2468` |
| Face 1:1 | `capture-demo-ok` passes, `capture-demo-spoof` fails |
| Face against the bureau selfie (onboarding) | `capture-demo-bureau-ok` passes |
| Onboarding identities | `synth-01` .. `synth-20` (customers 101 .. 120) |
| Orchestrator API key (`bank-app`) | `aao_demobank0_demo-bank-app-synthetic-not-secret-000` |

The public defaults of `BANK_AAO_API_KEY`, `BANK_DEVICE_KEY` and `BANK_SERVER_SECRET` are
refused unless `BANK_ENVIRONMENT=local`.

## API

Base path `/v1`. Money is always a decimal **string** in BRL (`"150.00"`); a JSON number is
refused. Every state-changing call needs `Idempotency-Key: <uuid>`; a retry with the same key
and body replays the first answer (`Idempotent-Replayed: true`), with another body it is
`422 IDEMPOTENCY_KEY_REUSED`. Errors are `{"error": CODE, "message": ...}`; a 422 lists the
bad `fields` and never echoes a value.

| Method | Path | Auth | Idempotent | What |
|---|---|---|---|---|
| GET | `/onboarding/identities` | none | | demo mode only: the synthetic identity pool (masked) |
| POST | `/onboarding/accounts` | none | yes | open an account: `profile_change` decision |
| GET | `/customers` | none | | demo mode only: the login picker (handle, first name, masked CPF) |
| POST | `/sessions` | none | yes | log in on a bound install: `login` decision |
| POST | `/bindings` | none | yes | bind this install (optionally replacing one): `profile_change` |
| POST | `/sessions/logout` | session | yes | 204 (a retry with the same key replays it) |
| PUT | `/me/password` | session | yes | first password after onboarding |
| GET | `/challenges/{id}` | session or flow token | | the challenge's state |
| POST | `/challenges/{id}/dispatch` | session or flow token | yes | send the OTP |
| POST | `/challenges/{id}/attempts` | session or flow token | yes | answer; finishes the pending action |
| GET | `/me` | session | | profile and balance |
| GET | `/me/statement` | session | | ledger lines and recent operations |
| POST | `/pix/keys/lookup` | session | | masked synthetic recipient of a key |
| POST | `/pix` | session | yes | send a Pix: `pix` decision |
| GET | `/pix/{operation_id}` | session | | a Pix's state (polls a held Pix's review) |
| GET | `/credit/offer` | session | | limit, rate, installment choices |
| POST | `/credit/simulations` | session | | price-table simulation |
| POST | `/credit/requests` | session | yes | request credit: `credit_request` decision |
| GET | `/credit/requests/{operation_id}` | session | | a request's state |
| GET | `/security/devices` | session | | trusted and previous installs |
| GET | `/security/logins` | session | | last 30 days of logins, state-level region |
| GET | `/security/pix-limits` | session | | per-Pix and daily limits, day and night |
| GET | `/demo` | none | | demo mode only (404 otherwise): scenarios and credentials |
| GET | `/demo/events` | session | | demo mode only: the customer's last decisions |

Every action answers an `ActionResult`:

```json
{
  "status": "completed | challenge_required | denied | in_review",
  "why_category": "new_device | new_place | high_value | recent_change | new_account | protection_mode | security_floor | null",
  "challenge": {"challenge_id": "...", "factor": "otp_sms", "status": "pending", "dispatched": false,
                "remaining_attempts": 3, "expires_at": "...", "why_category": "new_place",
                "switch_reason": "send_failed | sim | otp_suspended | null", "demo_otp_code": "123456 | null",
                "masked_phone": "(11) •••••-0001 | null"},
  "flow_token": "only before a session exists (onboarding, binding, login)",
  "session": {"token": "...", "idle_timeout_seconds": 600, "handle": "marina", "first_name": "Marina", "password_set": true},
  "operation": {"operation_id": "...", "kind": "pix | credit", "status": "awaiting_challenge | completed | denied | in_review",
                "amount_brl": "150.00", "created_at": "...", "review_deadline": null, "result": null, "details": {}}
}
```

The device credential: on binding (and onboarding) the app sends `device_secret`, 32 random
bytes in base64url, once; on login it sends `device_secret_sha256`, the hex SHA-256 of those
bytes. The bank stores only an HMAC of that digest under `BANK_DEVICE_KEY`, so its database
alone is not a credential.

`masked_phone` ("Por SMS para (11) •••••-0001") is set on OTP challenges only, in the answers
of `GET /challenges/{id}`, dispatch and attempts (the first decision answer carries none: the
app reads it when it dispatches). It shows the DDD and the last 4 digits of the customer's
(or, in onboarding, the identity's) synthetic phone, never the whole number.

A replayed login whose session has since ended answers `401 SESSION_EXPIRED`: log in again
with a new `Idempotency-Key`.

## Run

```bash
make bank-install                 # pip install -e "bank[dev]" (its own pyproject)
make bank-test                    # ruff, mypy --strict, pytest on memory and Postgres stores
make bank-up                      # docker compose: api (demo scenarios, shadow scoring) + bank
```

- The bank listens on `http://localhost:8100` (`/docs` for OpenAPI).
- `make bank-test` needs Postgres with the `bank_test` database (the compose init script
  creates the `bank` role, `bank` and `bank_test`; a volume created before this step needs
  `make down` first). Set `BANK_TEST_DATABASE_URL` to point elsewhere.
- `BANK_E2E_ORCHESTRATOR_URL=http://localhost:8000 make bank-test` adds end-to-end tests
  against a running orchestrator (memory mode is enough, started with
  `AAO_DEMO_SCENARIOS=true`).
- Without `BANK_DATABASE_URL` the service runs on an in-memory store seeded at start:
  `BANK_DEMO=true uvicorn --factory bank_sim.main:create_app --port 8100`.
- The orchestrator's active policy decides the factors. Its seed activates `policy-v1`; the
  face onboarding and the new-account Pix hold need `policy-v4` or later, activated by the PM
  (`python -m orchestrator.cli policies activate <version> --approved-by <name>`).

## Contract with the orchestrator

`tests/contract/orchestrator_openapi.json` is a snapshot of the orchestrator operations the
bank calls. The orchestrator's suite fails when its API drifts from it (regenerate with
`AAO_UPDATE_BANK_SNAPSHOT=1 pytest tests/unit/api/test_bank_contract_snapshot.py` at the repo
root); the bank's suite checks its client and its `AppSignals` copy against it.
