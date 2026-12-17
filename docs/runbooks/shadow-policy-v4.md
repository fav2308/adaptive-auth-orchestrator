# Runbook: policy-v4 in shadow, then promotion (ADR-0029)

Puts `policy-v4` in shadow against `policy-v3`, measures it for at least 14 days and promotes
it only when every criterion passes. Everything here is SYNTHETIC: simulated providers,
public demo keys, synthetic prices. The flow is tested end to end in
`tests/integration/test_shadow_rollout.py` (Postgres, Redis, CLI and HTTP API).

## What the shadow does and does not do
- It runs the full v4 decision path on every decision: factor, Pix limit, OTP
  suspension, SIM check, face enrollment. The result goes **only** to the audit trail, the
  lake and `/inspect`.
- It never opens a challenge, bills, counts a Pix or suspends OTP. The customer always gets
  the `policy-v3` decision.
- The carrier is never asked for the shadow. If v3 did not ask, the shadow assumes the SIM
  unchanged (`skipped_in_shadow`). It is optimistic there, and the report counts those cases.
- A shadow failure or timeout (`AAO_SHADOW_TIMEOUT_MS`, 50 ms) never changes the decision. It
  counts against the error-rate criterion.

## 1. Prepare (once)
Postgres and Redis must be running, with `AAO_STORAGE_BACKEND=postgres` and
`AAO_IDEMPOTENCY_BACKEND=redis`. The Pix limit needs the shared Redis counter.
```bash
make up            # or your own Postgres + Redis, then: make migrate
make seed          # prices, consumers, demo keys, policies (policy-v1 active if none)
```

## 2. Activate v3, then shadow v4 (plan B-i)
```bash
python -m orchestrator.cli policies activate policy-v3 --approved-by <product-owner>
python -m orchestrator.cli policies shadow policy-v4 --approved-by <product-owner>
python -m orchestrator.cli policies list    # policy-v3 active, policy-v4 shadow
```
Running processes pick the change up within `AAO_CATALOG_REFRESH_SECONDS` (30 s). Note the
start date: the 14 days count from the first shadowed decision in the lake.

## 3. Demo traffic (local)
Open `http://localhost:8000/inspect` and run the scenarios, for example "Mudança de cadastro".
Each decision row shows the shadow result: `policy-v4: <outcome · assurance · factor> (<kind>)`.
A more permissive decision or a shadow error is shown in red; hover to see the shadow reason
codes. The demo subjects below are not page scenarios. Send them with curl, changing
`subject_id`, `device_id`, `use_case` and the consumer key:

| Case | Subject / device | v3 (decides) | v4 (shadow) |
|---|---|---|---|
| Profile change | `subj-demo-regular` | WhatsApp OTP | face, `stricter` |
| Mule account | `subj-demo-new-account`, Pix R$ 2,000 then R$ 1,500 | step-up | second Pix: `manual_review`, `NEW_ACCOUNT_PIX_LIMIT` |
| No enrolled face | `subj-demo-no-face`, profile change | WhatsApp OTP | `manual_review`, `FACE_NOT_ENROLLED` |
| SIM swap | `subj-demo-sim-swap`, `dev-demo-emulator`, login | WhatsApp OTP | OTP, SIM `skipped_in_shadow` |

With curl (the key is public and SYNTHETIC):
```bash
KEY=aao_demopix0_demo-pix-app-synthetic-not-secret-00
for VALUE in 2000.00 1500.00; do
  EVENT=$(python -c 'import uuid; print(uuid.uuid4())')
  curl -s localhost:8000/v1/decisions -H "Authorization: Bearer $KEY" \
    -H "Idempotency-Key: $EVENT" -H 'Content-Type: application/json' \
    -d "{\"event_id\":\"$EVENT\",\"cost_center\":\"CC-3300\",\"business_unit\":\"payments\",
         \"use_case\":\"pix\",\"channel\":\"app\",\"subject_id\":\"subj-demo-new-account\",
         \"device_id\":\"dev-demo-trusted\",\"value_brl\":\"$VALUE\",
         \"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"; echo
done
```

## 4. Monitor (daily)
```bash
make lake-export   # incremental: appends new decisions to data/lake
python -m orchestrator.cli policies shadow-report --lake data/lake \
  --review-capacity 40 --json shadow-report.json   # or: make shadow-report
```
Use `--version policy-v4` if another version was shadowed in the same lake. What to look at:
- **Divergence by use case.** Expected: `stricter` on profile change (face) and on held Pix;
  `none` on login and ordinary Pix.
- **`more_permissive` must stay at 0.** Open the listed events in `/inspect`. One case is
  enough to stop and investigate.
- **Added reviews.** The average per day must fit the team's capacity: 40 reviews per day
  (product owner). Also watch the peak day.
- **Shadow errors.** A growing `TimeoutError` usually means a slow Pix counter or face
  enrollment lookup. A constant error on one use case means a bug.
- **Cost.** v4 asks for face (R$ 0.60, synthetic) where v3 sent an OTP. The report shows the
  factor-cost delta.

Stop the shadow at any time without effect on customers:
```bash
python -m orchestrator.cli policies unshadow policy-v4 --approved-by <name>
```

## 5. Promotion criteria (plan C)
The report marks each one `pass` or `FAIL`:

| Criterion | Rule |
|---|---|
| `days_in_shadow` | at least 14 days |
| `review_capacity` | added reviews per day ≤ 40 (`--review-capacity`) |
| `p95_latency` | decision p95 < 300 ms with the shadow running |
| `no_more_permissive` | no decision more permissive than v3 |
| `shadow_error_rate` | shadow errors < 1% |

The report never promotes. With every criterion passing and the product owner's approval:
```bash
python -m orchestrator.cli policies activate policy-v4 --approved-by <product-owner>
```
`policy-v3` becomes `retired`, and nothing is shadowed any more.

## 6. After promotion
- The first days with v4 bill face challenges and SIM checks: watch showback and the budget
  alerts per cost center.
- Watch the manual-review queue (`review` CLI) and OTP suspensions (`otp status`).
- **Rollback**, effective within the refresh interval:
  `python -m orchestrator.cli policies activate policy-v3 --approved-by <product-owner>`.

## Known limits
- The SIM checks skipped in shadow are not measured: after promotion, some OTPs become face
  where the carrier reports a recent SIM change.
- The review capacity (40 per day) covers only the reviews the shadow adds; the queue already
  has the reviews `policy-v3` sends today.
- The synthetic generator has no legitimate young accounts. On real traffic, the Pix-limit
  reviews of legitimate customers are only known from the shadow itself.
