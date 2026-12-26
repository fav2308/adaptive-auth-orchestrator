# ADR-0052: Simulated bank app, bank backend and derived device signals
**Status:** Accepted · **Date:** 2026-12-22 (PM approved all open questions with their defaults)

## Context
Phase 5 builds a simulated Brazilian bank app. It runs on iOS and Android, and it feeds the
orchestrator as if the orchestrator were integrated into a real bank app. The PM approved the
plan and decisions A–F on 2026-12-22 (`docs/team/README.md`):
- React Native + Expo, run through Expo Go only (E).
- Hybrid sensors: real sensors run on the phone, and only derived signals leave it. A demo
  panel overrides them with SYNTHETIC situations.
- A bank backend sits between the app and the orchestrator (A).
- New rules start in shadow (B). Consumer `bank-app` pays (C). 5 synthetic customers (D).
- Behavioral biometrics are a per-customer statistical baseline, with ML later (F).

Today a decision already accepts `network_id` and a `location` rounded to 0.1° (ADR-0023).
The active scorer is `rules-v1`, and `rules-v3` runs in shadow over the feature store
(ADR-0015, ADR-0016). This ADR fixes the components, the signal contract and the rules
around them. Steps 5.2 to 5.9 implement it.

## Decision
1. **Three components, two trust boundaries.**

   | Component | Where | Holds | Talks to |
   |---|---|---|---|
   | App | `mobile/` (Expo, TypeScript) | session token, device credential, install salt | bank backend only |
   | Bank backend | `bank/`, its own FastAPI app | customers, accounts, sessions, ledger, the `bank-app` API key | orchestrator `/v1/decisions`, `/v1/challenges` |
   | Orchestrator | `src/orchestrator/` | as today | providers (simulators) |

   - **`bank/` is its own service**, with its own `pyproject.toml`, package `bank_sim`,
     Dockerfile, tests and database (`bank`, in the same Postgres server, with its own
     user). It shares only the HTTP contract with the orchestrator. A test fails if
     `bank_sim` imports `orchestrator`. Why not a package inside the orchestrator: a real bank
     is a separate system, and coupling them would let bank logic leak into the domain.
   - **Keys.** The orchestrator key (`aao_...` of `bank-app`) lives only in the bank
     backend's environment (`BANK_AAO_API_KEY`). The app never sees it or any operator key.
     Locally a public SYNTHETIC demo key is used, as for the other consumers (ADR-0010).
   - **Customers (D).** 5 SYNTHETIC customers, each with a handle, a password (argon2id hash;
     the plain passwords are public and documented, since they are synthetic), an account, a
     balance and a synthetic CPF, ready for the demo.
   - **Onboarding, simulated (PM, 2026-12-22).** The app also opens new accounts, the
     "Orla" flow (the bank's name, chosen by the PM): consent, identity, selfie, device binding, password.
     - The identity is never typed in: the person picks a SYNTHETIC identity the bank
       generates (name, `synthetic_cpf`, phone, email). The bank refuses a CPF outside that
       set, so no real CPF can enter.
     - The selfie goes to the face simulator. Only its result and a reference are kept
       (rule 9).
     - Opening the account and binding its first install is one `profile_change` decision,
       with the same floor as any binding. A dedicated `onboarding` use case is open
       question 18.
     - There is no real KYC and no bureau call beyond the simulators.
   - **Device binding.** On first launch the app creates an `install_id` (UUIDv4) and a
     32-byte `device_secret`, and keeps both in `expo-secure-store`. A login from an unbound
     install asks the orchestrator first. The bank binds the install only after an `allow`
     or a passed challenge, and stores the secret's SHA-256 only.
   - **Session.** An opaque 32-byte token, sent as `Authorization: Bearer`, stored as its
     SHA-256, bound to one customer and one install, with an idle timeout (open question 4).
   - **Ids sent to the orchestrator.** `subject_id` is `bank-cust-<n>`. `device_id` is
     `bank-dev-` plus 16 hex characters of an HMAC of the `install_id` under a bank key, so
     the orchestrator never sees the install id. `customer_document` is the synthetic CPF
     (ADR-0051), so analysts can find the customer by CPF.

2. **Signal contract: one optional nested object, `app_signals`.**
   - It is added to `POST /v1/decisions`. Existing consumers send nothing and see no change.
     Every level is `extra="forbid"`, so an unknown field such as `lat`, `ssid` or `keys`
     answers `422 INVALID_APP_SIGNALS`. The 422 never echoes values.
   - The app sends the same object to the bank backend. The bank validates it, adds nothing,
     forwards it, and never logs or stores it.

   | Field | Type and range | Derived on the phone |
   |---|---|---|
   | `schema_version` | `"app-signals-v1"` | constant |
   | `source` | `device` \| `scenario` | `scenario` when the demo panel is on |
   | `scenario` | enum (§3), required iff `source=scenario` | panel choice |
   | `collected_at` | aware datetime, at most 5 min before the event | phone clock |
   | `typing.field` | `password` \| `pix_amount` | which input was measured |
   | `typing.sample_size` | int 2..256 | count of intervals between text changes |
   | `typing.interval_mean_ms` | int 0..5000 | mean of those intervals |
   | `typing.interval_stdev_ms` | int 0..5000 | their standard deviation |
   | `typing.pasted` | bool | a change added more than one character at once |
   | `touch.tap_count` | int 0..1000 | taps on the screen of the flow |
   | `touch.interval_mean_ms`, `touch.interval_stdev_ms` | int 0..10000 | between taps |
   | `geo.geohash` | base32 string, exactly 5 chars (about 4.9 × 4.9 km) | encoded on the phone from a when-in-use fix |
   | `geo.permission` | `granted` \| `denied` \| `unavailable` | OS permission |
   | `network.kind` | `wifi` \| `cellular` \| `offline` \| `unknown` | `@react-native-community/netinfo` |
   | `network.wifi_hash` | 16 lowercase hex, only when `kind=wifi` | first 16 hex of HMAC-SHA256(install salt, SSID) |
   | `device.platform` | `ios` \| `android` | `Platform.OS` |
   | `device.os_major` | int 7..99 | OS version |
   | `device.physical` | bool \| null | `expo-device` `isDevice` (false = emulator) |
   | `device.rooted` | bool \| null | `expo-device` root check, Android only; iOS null |
   | `device.app_version` | semver | app manifest |

   - **Cadence is measured from timestamps only.** The app records when the text length
     changes (`onChangeText`), never what changed. Key-hold time is not measured: React
     Native does not expose it reliably on soft keyboards.
   - **Never leaves the phone:**
     - raw coordinates, a reverse-geocoded address or city (reverse geocoding would send
       coordinates to Apple or Google);
     - SSID, BSSID or IP addresses;
     - keystrokes, typed content, single key timings, touch coordinates;
     - the install salt, `install_id` or `device_secret` in clear (except the secret once,
       at binding);
     - camera images, contacts, the phone number.
   - **Mapping into the event, in the orchestrator.** A pure domain function maps:
     - `geo.geohash` to the cell center, which becomes the existing `location` (rounded to
       0.1°), and the geohash is then dropped;
     - `network.wifi_hash` to the existing `network_id` as `wifi:<hash>`.

     So `rules-v3`'s habitual context works unchanged. A request that sends both `location`
     and `geo`, or both `network_id` and `wifi_hash`, answers `422 CONFLICTING_CONTEXT`.
   - **Server-side signals are not trusted from the phone.** Pix velocity comes from the
     orchestrator's own `PixVolumeStore` (ADR-0028), and SIM swap from the carrier check
     (ADR-0026). App device flags are self-reported: they get their own reason codes and
     never replace the device provider's `DEVICE_EMULATOR` or `DEVICE_ROOTED`.

3. **Demo scenarios are marked and never learned from.**

   | Scenario id | The app overrides | Server-side simulators (demo only) |
   |---|---|---|
   | `travel` | `geo` to a synthetic far cell | device sim: `location_mismatch` |
   | `new_wifi` | a fresh random `wifi_hash` | none |
   | `sim_swap` | nothing | SIM sim: changed 1 day ago |
   | `pix_burst` | nothing; the app sends several real Pix fast | none |
   | `new_device` | a fresh `install_id` (forces binding) | none |

   - Every scenario event carries `source=scenario` and its id. The decision's audit entry
     keeps them in its `app_signals` section (with `sections` since 5.8b). The lake gets an `app_scenario` column, and
     the dashboard shows a "DEMO" badge on the case and the trace (5.8).
   - **Excluded from learning (tested):** feature materialization, backtests, the cadence
     baseline, the pattern investigator and the policy optimizer skip scenario events. A
     verdict on a scenario case is not a label.
   - **Simulator directives.** Only simulators read a scenario, and real adapters ignore
     it. Three guards:
     - `AAO_DEMO_SCENARIOS=true`, which the API refuses to start with when
       `AAO_ENVIRONMENT=production`;
     - only for a consumer with `demo = true` in the registry (`bank-app`);
     - a directive may only make a signal riskier, never safer.

     With directives off, a scenario event is still marked, but simulators behave normally.
   - The app shows a persistent "DEMO" banner on every screen while the panel is on (5.4).

4. **Scoring: a new shadow scorer, a per-customer baseline (B, F).**
   - The active scorer (`rules-v1`) and every policy stay unchanged. `rules-v4` =
     `rules-v3` plus the app-signal rules, and replaces v3 as the shadow scorer. v3 stays in
     the backtest. Promotion needs a backtest and the PM's approval.
   - **Cadence baseline: a new port, `BehaviorBaselineStore`.** The lake feature store is
     batch, so it would not see a customer's last logins in a live demo.
     - Redis adapter (memory for tests), like `PixVolumeStore`: one sorted set per customer
       and field, `aao:baseline:cadence-v1:<subject_id>:<field>`.
     - Each member is `<event_id>|<interval_mean_ms>`, so a retry adds nothing. It keeps the
       last N samples, and the key expires when idle.
     - It is read concurrently with enrichment under `AAO_BASELINE_TIMEOUT_MS` (20 ms), so
       it adds no latency in the normal case.
     - It is written after the decision is recorded, only from `source=device` events with
       the outcomes in open question 6. A failed write is logged and never fails the
       decision.
   - **Comparison.** The z-score of the event's `interval_mean_ms` against the baseline's
     mean and standard deviation, when the baseline has at least K samples.
   - **Cold start and unknown.** Fewer than K samples is `BEHAVIOR_NO_BASELINE`. A store
     error or timeout is `BEHAVIOR_BASELINE_UNAVAILABLE`. Unknown is never safe
     (ADR-0015 §6): neither can enable a trust rule.
   - **Reason codes for 5.2** (names only; points and thresholds are open questions):
     `TYPING_CADENCE_ANOMALY`, `TYPING_PASTED_CREDENTIAL`, `BEHAVIOR_NO_BASELINE`,
     `BEHAVIOR_BASELINE_UNAVAILABLE`, `WIFI_NEW_NETWORK`, `APP_DEVICE_EMULATOR`,
     `APP_DEVICE_ROOTED`, `PIX_VELOCITY_1H`.
   - The shadow section of the audit entry records the inputs as results: `cadence_z`
     (rounded to 0.1), `sample_size`, `baseline_count`. It never records the cadence means
     (rule 9, see §7).

5. **Failure and safety.**
   - **Idempotency end to end.** The app sends `Idempotency-Key` (UUIDv4) on every
     state-changing call. The bank derives `event_id` = UUIDv5(bank namespace, key) and
     forwards the same key, so a retry at any hop replays the same decision.
   - **Orchestrator unreachable or 5xx at the bank:** nothing is allowed. Login answers
     `503 ORCHESTRATOR_UNAVAILABLE` (open question 1), and a Pix is denied, never queued.
     The bank never fails open.
   - **Inside the orchestrator** the fail-safe matrix is unchanged: login degrades with
     friction, a high-value Pix denies, and a bureau-only outage on login adds points
     (ADR-0024).
   - **Missing app signals** (permission denied, offline) are `null` = unknown. They never
     fail a request.
   - **The security floor per event type is unchanged.** No app signal and no scenario can
     lower it.

6. **Cost (C).**
   - New registry entry `bank-app` with its own SYNTHETIC cost center (open question 13),
     `demo = true`, and use cases `login`, `pix`, `credit_request` and `profile_change`.
   - Every enrichment, factor and SIM check of the app's events is a `cost_event` of
     `bank-app` (ADR-0003). The bank backend pays nothing else.
   - App signals are input from the consumer, like `network_id`, and the baseline read is
     internal. The proposal is no `cost_event` for them (open question 14).

7. **LGPD.**
   - **Personal data here:** location (the geohash, then the 0.1° cell), the Wi-Fi hash and
     the device ids (pseudonymous).
   - **Sensitive data:** typing cadence is behavioral biometrics. The legal basis is LGPD
     art. 11, II, g (fraud prevention in authentication).
   - **What is kept, and where:**
     - The cadence means live only in the baseline store, with an idle TTL (open
       question 15).
     - The audit trail and the lake keep results only (§4) and the 0.1° cell, as today.
     - The geohash and the salt are never stored by any server.
   - **Consent.** One in-app screen explains each signal before the OS prompts. Each signal
     can be turned off, which sends `null`. Location is when-in-use only.
   - **LLMs.** `app_signals` never enters the explainer's, the case reviewer's or the
     investigator's facts. They see reason codes and the scenario flag only (ADR-0018).
   - **Erasure:** deleting a baseline key is possible. For audit rows, the open item of
     ADR-0051 (crypto-shredding) still applies.

8. **Testing, with everything mocked.**

   | Where | What is tested |
   |---|---|
   | Orchestrator (5.2) | `AppSignals` ranges and each forbidden field; the mapping and `CONFLICTING_CONTEXT`; `rules-v4` as pure functions; the baseline store (memory, and Redis in integration tests), idempotent writes, scenario exclusion; the directive guards; LLM facts without `app_signals`; the lake column; p95 with the baseline read on |
   | Bank (5.3) | unit tests against a fake orchestrator (`httpx.MockTransport`); a contract test against a committed snapshot of the orchestrator's OpenAPI; an end-to-end compose test |
   | App (5.5–5.7) | Jest tests of the derivations (cadence from synthetic timestamps, geohash, HMAC); sensors behind an interface with simulated implementations; a privacy test that the outgoing keys match the allowlist above |
   | Synthetic lake | a new generator version with app signals and a history for the 5 customers, so `rules-v4` can be backtested |

   **QA checks:** no forbidden field in a captured payload; no API key in the app bundle;
   scenario marking in the audit and the dashboard; fail-safe with the orchestrator down;
   retries replay; pt-BR and en-US copy; accessibility on both platforms.

## Consequences
- The orchestrator gains one optional request object, one port and one shadow scorer. It
  knows nothing about the bank.
- **In the demo, only existing signals change the active decision:** device, SIM, bureau
  and the Pix limit, driven by the directives. The new app signals show up as shadow
  divergence until the PM promotes `rules-v4` (open question 17).
- **The shadow scorer needs Redis and `AAO_SHADOW_SCORING=true`**, which the demo compose
  must set.
- **Habitual context needs features-v2 history.** The 5 customers need a seeded history in
  the lake, and app events reach the features only after export and `make features`.
- **Promoting any v2-type scorer to active is not built.** The decision path takes a
  v1-shaped `ScoringRules`. Promotion needs its own step and ADR.
- **Expo Go limits:**
  - iOS does not give the SSID without an entitlement that Expo Go lacks, so `wifi_hash` is
    often `null` on iPhone;
  - root detection is Android-only;
  - there is no hardware-backed key, so the device secret lives in `expo-secure-store`.
- **Simulators answer by hash of the id.** New bank device ids can come out as emulator or
  new at random. 5.3 adds demo profiles for the bank's devices.
- Behavioral biometrics are now processed. The risk is bounded: aggregates only, results
  only in the audit, a TTL on the baseline.

## Open questions for the PM (answered 2026-12-22: all defaults approved)
| # | Question | Proposed default |
|---|---|---|
| 1 | Bank cannot reach the orchestrator on login | refuse (503), no read-only session |
| 2 | What binding a new install is | a `profile_change` decision (floor substantial, face per ADR-0027) |
| 3 | Bound installs per customer | 2 |
| 4 | Session idle timeout | 10 minutes |
| 5 | Baseline size N, minimum K, scope | N = 20, K = 5, per customer and field |
| 6 | Which events feed the baseline | `allow`, and a step-up whose challenge passed |
| 7 | `BEHAVIOR_NO_BASELINE` adds points? | yes, weight from the backtest |
| 8 | Anomaly threshold; pasted password | z ≥ 3; `TYPING_PASTED_CREDENTIAL` scored |
| 9 | App-reported emulator or root | scored, blocks `HABITUAL_CONTEXT`, never a hard block |
| 10 | Wi-Fi salt scope | per install |
| 11 | Pix velocity | count in 1 h from `PixVolumeStore`, threshold from the backtest |
| 12 | A denied permission is risk? | no points; it only keeps trust rules off |
| 13 | `bank-app` registry entry | `CC-5500`, BU `digital-bank`, R$ 2,000/month |
| 14 | Price for app signals | none, no `cost_event` |
| 15 | Baseline retention | 90 days idle TTL |
| 16 | Where directives may run | any environment except `production` |
| 17 | Active decision in the demo | existing signals only; new ones in shadow |
| 18 | Account opening as its own use case | no: `profile_change`; an `onboarding` use case needs its own policy step |

## Implementation notes (5.2a, PM-approved 2026-12-22)
- `collected_at` may run at most 30 s ahead of the event time or the server clock (clock skew).
- Freshness is checked against both the event time and the server clock; stale signals are
  refused with `422 INVALID_APP_SIGNALS`, inside the idempotent run (a retry replays).
- The audit `app_signals` marker keeps only `schema_version`, `source` and `scenario`
  (extended with `sections` in 5.8b; see those notes).
- `device.app_version` is plain `X.Y.Z`.
- `geo.geohash` requires `permission=granted`; `device.rooted` is always `null` on iOS.

## Implementation notes (5.2b, PM-approved 2026-12-22)
- **Scenario acceptance guard (QA finding M1).** `source=scenario` is accepted only when the
  consumer has `demo = true`, `AAO_DEMO_SCENARIOS=true` and the environment is not
  `production`; otherwise `422 INVALID_APP_SIGNALS`. This tightens §3 ("with directives off,
  a scenario event is still marked"): with the flag off a scenario event is refused, so no end
  user can opt their events out of learning. One function (`scenarios_allowed`) serves both
  this guard and the simulator directives.
- **Directives.** The guard functions (`directive_for`, `steer_device`, `steer_sim`) are in
  place and tested; making the simulators read them is part of 5.3 (bank demo profiles).
- **Cadence.** z = (mean − baseline mean) / max(sample stdev, 20 ms), rounded to 0.1; it fires
  in either direction (|z| ≥ 3). A pasted input does not feed the baseline.
- **Step-up samples.** The decision holds the sample in the store under the challenge's id
  until that challenge passes (it expires with the challenge, and a late release is refused),
  so the cadence mean never has to be kept anywhere else. Keyed by challenge, a second
  decision of the same event cannot slip its sample in through the first challenge. A
  per-customer index lets erasure delete held samples too. One event is one sample
  (Redis layout `cadence-v2`).
- **Write path.** The sample is written in the background after the decision is recorded,
  under its own timeout, so it adds nothing to the answer and the SLA budget is unchanged
  (a sequential stage would have taken the default shadow budget over 300 ms).
- **`WIFI_NEW_NETWORK`** fires only when the customer has history and the network is not in
  `networks_90d`; without history the existing no-history/unavailable points apply.
- **`PIX_VELOCITY_1H`** is server-side, so it applies to every Pix in the shadow, not only the
  app's. A counter that does not answer adds nothing (shadow only).
- **Weights are provisional** (`APP_RULES_V1.provisional`, audit `weights = provisional`)
  until the lake has app signals and the backtest runs.
- **Reads.** Baseline and Pix count are read together under `AAO_BASELINE_TIMEOUT_MS`, in
  parallel with enrichment, and counted in the SLA budget. The baseline exists only with
  `AAO_SHADOW_SCORING=true`.

## Implementation notes (5.3, PM-approved 2026-12-23)
- **PM decisions (2026-12-23).**
  - Money: the 5 seeded customers keep their own SYNTHETIC balances (marina R$ 12,500.00,
    joao R$ 3,200.50, ana R$ 48,000.00, pedro R$ 750.00, lucia R$ 5,000.00); an account
    opened through onboarding starts with an opening credit of R$ 1,000.00 and a credit
    limit of R$ 5,000.00.
  - Pix limits R$ 5,000 per Pix and R$ 20,000 per day, the same at night.
  - Password lockout after 3 failures for 15 minutes; every seeded customer uses `2468`.
  - Credit at 2.49% a month, no IOF. **Outstanding credit reduces the available limit**
    (m5): with no repayment yet, everything disbursed is outstanding. `GET /credit/offer`
    returns the remaining limit, a simulation or request above it answers
    `422 CREDIT_OUT_OF_RANGE`, and the limit is checked again under the customer's lock when
    the money moves (an allowed request, a passed challenge, a released review); a request
    the limit no longer covers is denied with `result = limit_exceeded`.
  - Sessions: 12-hour absolute lifetime on top of the 10-minute idle timeout.
  - The compose demo keeps the seeded `policy-v1`; the PM activates `policy-v4`/`v5` with
    the CLI.
  - `SECURITY_FLOOR_APPLIED` stays out of `protection_mode`.
- **Device credential.** At binding (and onboarding) the app sends `device_secret` once; at
  login it sends `device_secret_sha256`. The bank stores `credential_hmac` =
  HMAC-SHA256(`BANK_DEVICE_KEY`, digest), never the digest itself, hashes what the app sends
  at login the same way and compares in constant time (QA 5.3 M1). A pending bind or
  onboarding holds the verifier only until it ends, then it is cleared. A leaked database
  alone is therefore not a device credential; a leaked database plus the device key still
  is. Migration `0002` unbinds installs bound before the fix (their digest was stored in
  clear and cannot be converted without the key), so they bind again. A challenge-response
  with a hardware-backed (e.g. Ed25519) key stays a later ADR.
- **Tokens.** Session and flow tokens are an HMAC of (purpose, scope, idempotency key) under
  `BANK_SERVER_SECRET`, so a replayed request returns the same token without storing it; only
  the SHA-256 is stored. A flow token lets a customer without a session (onboarding, binding,
  login) relay only their own pending challenge.
- **Idempotency at the bank.** Records keyed by (scope, key); the request fingerprint is an
  HMAC (a 4-digit password inside cannot be brute-forced back). Only successful answers are
  recorded, so a 503 can be retried with the same key. A record stuck in progress for more
  than 30 s is taken over with its original event time, so the orchestrator replays the same
  decision; the takeover refreshes `claimed_at`, so a second retry cannot take it over at
  once. A retry after a crash past the booking finds the operation by its `event_id` and
  answers from it (and recreates a missing pending challenge row), never booking twice
  (QA 5.3 M3). A replay that would hand back a session token checks the session first: if
  it was logged out, revoked or timed out, the replay answers `401 SESSION_EXPIRED` rather
  than re-issuing a session, since a new session needs a new decision (QA 5.3 m7). Logout
  is idempotent too: a retry with the same key replays the 204.
- **Onboarding selfie.** The bank keeps no selfie and calls no face provider: the face check
  is the orchestrator's `face_bureau_match` challenge, which `policy-v4`+ asks on a
  `profile_change` without an enrolled face. Under `policy-v1`..`v3` onboarding has no selfie.
- **Simulator profiles.** The bank's ids get pinned, deterministic profiles by longest prefix
  (`bank-dev-*` clean device, `bank-cust-*` no SIM change, `bank-cust-5` a 10-day-old
  account, onboarding subjects 101–120 without a face). The profiles match on the id alone,
  so they apply to any consumer that sends such an id, not only `bank-app` (simulators
  only; a real adapter never reads them). An onboarding subject leaves "no face" once its
  bureau selfie passes: the simulator enrolls the face and that wins over the profile. Known
  demo limit: that enrollment lives in the orchestrator process and is lost on restart. The `travel` and `sim_swap`
  directives are applied only by simulators that implement the steerable ports; the audit
  gets a `demo_directive` section when one applies.
- **`why_category`.** Reason codes map to six categories with this priority:
  `protection_mode` (degraded or unavailable signals; `FRAUD_FLAGS`, `DEVICE_EMULATOR`,
  `DEVICE_ROOTED`, `APP_DEVICE_EMULATOR`, `APP_DEVICE_ROOTED`; `SECURITY_FLOOR_DENY`,
  `SECURITY_FLOOR_BLOCK`) > `recent_change` > `new_account` >
  `new_device` > `new_place` > `high_value`; an unknown set falls back to
  `protection_mode`. `SECURITY_FLOOR_APPLIED` is not in `protection_mode`: it is the normal
  floor of an event type (every binding, a high-value Pix) and the other codes explain it.
  A binding is `new_device` unless `protection_mode` or `recent_change` applies.
  Since 5.7b (PM Q9) a seventh category, `security_floor`, covers a decision whose only code
  is `SECURITY_FLOOR_APPLIED` (outside a binding, which stays `new_device`).
- **Pix outcomes at the bank.** A step-up books only after the challenge passes; a failed
  Pix challenge is a deny (the design showed review). A review holds the amount
  (`pix_hold`) and the bank polls `/v1/decisions/{event_id}/review`: released books it,
  denied or expired releases the hold. A held Pix cannot be cancelled yet. A credit request
  whose challenge failed goes to review (`review_origin = challenge`); if the orchestrator
  answers 404 for its review, it is final: denied with `result = not_reviewed`, nothing
  disbursed (QA 5.3 m4).
- **Daily Pix limit.** Checked before the decision (a fast 422), then again under the
  customer's lock when the money moves: at booking (allow, or the hold of a review) and when
  a step-up Pix's challenge passes. A Pix the limit no longer covers is denied with
  `result = limit_exceeded` (QA 5.3 M2). Holds count; a released hold turned into a Pix
  counts once.
- **Malformed answers.** An outcome, challenge status or review status outside the contract
  is no decision: login answers 503, a Pix or credit is denied (QA 5.3 m1).
- **Regions.** The security center shows a state name from the geohash's nearest state
  capital (within 600 km); the geohash itself is not stored.
- **Password attempts.** 3 failures lock the password for 15 minutes (`423 PASSWORD_LOCKED`).
  Each attempt is counted atomically before the argon2 check, so concurrent guesses cannot
  all get a verdict; a correct password resets the count (QA 5.3 M4).
- **Sessions.** 10 minutes idle and an absolute lifetime of 12 hours
  (`BANK_SESSION_MAX_HOURS`), whichever comes first (QA 5.3 m7).
- **Demo pickers.** `GET /v1/customers` and `GET /v1/onboarding/identities` exist only in demo
  mode (404 otherwise): the picker is a demo feature (QA 5.3 m6).
- **Demo event log.** `bank_event_log` is written only in demo mode and shows categories,
  never reason codes.
- **Contract.** A committed snapshot of the 5 orchestrator operations the bank calls; the
  orchestrator suite fails on drift, the bank suite checks its client against it.

## Implementation notes (5.5, PM-approved 2026-12-23)
- **Expo SDK 58, Expo Go only.** React Native 0.88, TypeScript strict. Only modules bundled in
  Expo Go: `expo-font`, `expo-secure-store`, `expo-crypto`, `expo-localization`,
  `expo-constants`, `react-native-svg`, `react-native-screens`, `react-native-safe-area-context`.
  No store build, no native module of our own.
- **Navigation: React Navigation (native stack), not expo-router.** Login is a state machine
  driven by the bank's answers, not by URLs. There is no URL linking, so no deep link can open
  a step of the flow, and secrets (the password between login and binding, the flow token)
  stay in memory, never in route params.
- **Session limits on the client.** Besides honouring every 401, the app ends the session
  itself after `idle_timeout_seconds` (10 min) without a request or 12 h after login
  (`BANK_SESSION_MAX_HOURS`, hard-coded in the app), checked every 15 s and when the app
  returns to the foreground; the person goes back to the unlock screen with the idle notice.
- **503 retry with the same key.** "Tentar de novo" on the 503 screen resends the last action
  with the same `Idempotency-Key` and body (the bank records only successes, so it runs
  again). The 503 screen then leaves the stack and the answer is applied by the screen that
  made the call (a wrong answer, an error or the next step shows there). A login replay
  answering `401 SESSION_EXPIRED` is sent once more with a new key. The last action (it holds
  the password) is forgotten on sign-out and when the flow ends (home, denied, review).
- **Copy.** The copywriter's JSON files unchanged, ICU through `intl-messageformat`; a
  two-locale `Intl.PluralRules` fallback is installed only when the engine has none. An unknown
  or missing `why_category` reads as `protection_mode`; a missing key renders generic copy,
  never the raw key.
- **Quality gate.** ESLint, Prettier, `tsc --noEmit` and Jest with a 90% coverage floor on
  statements, branches, functions and lines (CLAUDE.md). CI also scans `src/` and the
  offline `expo export` bundle for `aao_`/`aaop_` keys.
- **PM decisions (2026-12-23: all four defaults approved):**
  1. Login outside demo mode: `/v1/customers` is demo-only, so the picker shows "no customers".
     Default: login is demo-only in 5.5 (a handle field would need copy).
  2. Copy for the synthetic face captures: default, raw capture ids in the demo-styled block,
     filtered by factor (1:1 face vs bureau selfie), until the copywriter adds keys.
  3. Remembering the account: default, the last handle and first name (synthetic) are kept in
     expo-secure-store to offer the unlock screen; "Não é você?" and "Sair" forget them.
  4. Sign-out on Home: default, a tertiary "Sair" with the switch-account confirmation.

## Implementation notes (5.6, PM-approved 2026-12-23: all defaults, demo panel on by default)
- **Expo Go modules added:** `expo-location`, `@react-native-community/netinfo`, `expo-device`,
  `expo-application`, `expo-haptics`, `expo-clipboard` (all bundled in Expo Go SDK 58). Still no
  native module of our own and no third-party SDK that sends data out.
- **Sensors behind ports** (`mobile/src/signals/sensors.ts`). The ports hand raw readings to
  `DeviceSignalsBuilder` only; it turns the fix into a 5-character geohash and the SSID into
  HMAC-SHA256(install salt, SSID)[:16] at once and drops both. Nothing raw is returned, stored,
  logged or sent; a test drives the whole app with a precise coordinate and an SSID and checks
  every request body and console call.
- **Client allowlist** (`schema.ts`): a mirror of the bank's and the orchestrator's model, same
  keys, types, ranges and cross-field rules, plus freshness (5 min, 30 s skew). A section that
  breaks it is sent as `null`; an invalid envelope sends no `app_signals` at all.
- **Cadence:** intervals between text-length changes, each capped at the contract maximum
  (5000 ms typing, 10000 ms touch) before the statistics, so the values always fit the range;
  the latest 256 intervals; population standard deviation; fewer than 2 intervals (typing) or
  2 taps (touch) is `null`. The password entry rides on the login and on the binding that
  follows it (kept in memory up to 5 minutes). Touch counts every touch start on the app's
  screens (timestamps only) since the last decision; the demo panel's own taps are dropped
  however it closes (button, swipe down, Android back).
- **Location:** when-in-use only, one fix per action (a last-known fix up to 2 minutes old,
  else one low-accuracy fix with a 3 s timeout). Never asked and never read before ONB-11, even
  when the OS already granted it (in Expo Go the grant can come from another project), so until
  then `geo` is `{geohash: null, permission: "unavailable"}` and `wifi_hash` is `null`. Services off with permission granted is also
  `unavailable`; a failed fix is `granted` with `geohash: null`.
- **Consent order (as §7 requires):** ONB-02 once per install before anything is read
  (installs from 5.5 see it at their next launch); nothing is measured until ONB-12 (typing and
  touch need consent, ONB-12 shown and its switch on; the touch window restarts at each step);
  no location or Wi-Fi hash before ONB-11. ONB-11 and ONB-12 come after the first login or binding on the
  install (LOG-15). The switches (location, Wi-Fi hash, rhythm; on by default) live in
  secure-store as booleans; SEC-40 changes them. The last payload is kept in memory only.
- **Demo panel:** reachable (long-press 2 s on the mark, 7 taps on the version, an
  accessibility action) only when the bank's `GET /v1/demo` answers and the build flag
  `EXPO_PUBLIC_DEMO_PANEL` is not `0`. A stored scenario is never sent outside demo mode.
  `travel` and `new_wifi` override `geo`/`network` with SYNTHETIC values; `sim_swap` only tags
  (the orchestrator's directive does the rest, no bank endpoint is needed); `pix_burst` sends 5
  real Pix of R$ 700.00 to a SYNTHETIC random key, 20 s apart, behind a `PixSender` interface;
  `new_device` wipes the install id and secret and restarts at the picker. The persistent
  banner is part of the layout above every screen.
- **Haptics and motion:** `selection` on each pad key, `success` on a bound phone, `warning` on
  opening the panel, `error` plus one 4 pt shake on a wrong password or code; the shake is
  skipped with reduced motion.
- **Clock and bad signals (§5, never fail a request):** `collected_at` is stamped on the bank's
  clock, from the offset of its `Date` header (ignored under 2 s). A 422 `INVALID_APP_SIGNALS`
  is sent once more without `app_signals`, and a 503 retried after the signals went stale
  (4.5 min) drops them; both under a new `Idempotency-Key`, since the body changed. A quick
  retry still resends the same key and body.
- **Fix found on the way:** Expo inlines only literal `process.env.EXPO_PUBLIC_*` reads, so
  5.5's `bankUrl(process.env)` never saw `EXPO_PUBLIC_BANK_URL` on a phone. `config.ts` now
  reads each variable by name (checked in an exported bundle).
- **Open questions (defaults proposed):**
  1. Resolved (QA M5): a stale or refused signal set is dropped and resent under a new key, see
     "Clock and bad signals" above.
  2. The demo panel build flag: default on unless `EXPO_PUBLIC_DEMO_PANEL=0` (the bank's demo
     mode is the real gate), instead of off unless `=1` (Q-D1).
  3. A running `pix_burst` stops on off, on a switch to another scenario and when the panel
     closes; its Pix are always tagged `pix_burst`. A step-up inside the burst is left to
     expire. Default: as built.
  4. Resolved (QA M1-M3): nothing measured until ONB-12 / no location before ONB-11 (as ADR §7
     requires).
  5. SEC-40 and the version line sit on Home until the Security and "Você" tabs exist (5.7).
  6. Missing copy, rendered without new keys for now: the notice and terms pages (they open
     "Em breve"), "physical unknown" and "Wi-Fi without code" in SEC-40 (shown as "—").
  7. For 5.7 (Security tab): the ONB-02 line `onb.privacy.control` points to the controls; it
     stays as written now and is checked against where SEC-40 lands.
  8. Bank change requested: `GET /v1/demo` should say whether the orchestrator accepts
     scenarios (`directives: bool`); today the panel hides that line, and with the
     orchestrator's flag off a scenario event answers 422. (Done in 5.7.)

## Implementation notes (5.7, PM-approved 2026-12-23)
- **Tabs:** Início, Pix, Segurança, Você, as a tab bar inside the `Home` route (no new
  navigation package; a visited tab stays mounted and hidden, so its last reads stay on screen
  offline). Flows (Pix, statement, security details) are pushed full screen above the tabs.
  SEC-40 moved to Segurança ("O que lemos do seu celular"), the version line (7 taps open the
  demo panel), sign out, appearance and language to Você. `onb.privacy.control` already says
  "em Segurança", which is now true: no copy change.
- **Pix send (pix.md):** key → `POST /v1/pix/keys/lookup` (a read: no `Idempotency-Key`, the
  key in the body, never in a URL) → recipient → cents-first amount pad (`pix_amount`
  cadence: lengths only) → review → `POST /v1/pix` with `app_signals`. CNPJ keys are
  recognised and answered "not found" without a call (the bank has none).
- **Idempotency on Pix (stricter than the auth flows):** one key per draft, drawn
  synchronously when PIX-12 opens (pix.md); the body with its signals is built at the first
  send and then frozen. A confirm while another is in flight returns that one's promise, and
  the button has a ref guard (QA 5.7 B1: two fast taps booked two Pix). Any answerless
  failure (network, timeout, 409 in progress, 5xx, an unreadable answer) keeps the same
  action, and "Tentar de novo" resends the same key and the same bytes, even after leaving the
  screen; meanwhile "Alterar" and the swipe back are blocked, and a new Pix with the same
  recipient and amount resumes that key instead of making another (QA 5.7 m4). A Pix retry
  never drops stale signals on its own. Only a `422 INVALID_APP_SIGNALS` is resent once under a
  new key: without signals, or, for a demo scenario Pix (`pix_burst`), with freshly built
  signals that keep the scenario tag, so a burst Pix is never sent untagged; a second 422 is
  an error (QA 5.7 m8). This is safe because the bank now answers a key that already booked
  from its booking before any funds, limit or signals check, and judges signals freshness at
  the key's first event time (`call.started_at`), for Pix and credit (QA 5.7 M2, bank
  change). The challenge relay keeps the same rule per attempt.
- **Outcomes:** `completed` → PIX-23 and a receipt with the SIMULADO watermark (shared as text,
  watermark first and last); `challenge_required` → the shared challenge shell with the Pix
  context strip, relayed with the session; `denied` → PIX-24 by what happened (A: the policy
  said no, with "Não fui eu"; B: `protection_mode`; C: a failed or expired challenge, or a
  reviewer denial; D: the review expired; plus limit and balance variants for an operation
  refused when the money moved); `in_review` → PIX-25 with "Resposta até HH:MM" and the amount
  "reservado do seu saldo", polling `GET /v1/pix/{id}` at 5, 10, 20, then every 30 s, at once
  when the app returns to the foreground, stopping on a final state, a 401, a 404 or when the
  screen loses focus; then PIX-23 "Liberado…" or PIX-24 C/D. A 404 while polling shows an
  unknown state ("Algo não saiu como esperado"), never "em análise" forever (QA 5.7 m5). The
  release note gives a time only if the bank sends one (`released_at`, not sent today);
  otherwise it reads "Seu Pix foi liberado e enviado." (QA 5.7 m6). The amount screen and the
  held screen use the bank-corrected clock, as `PixFlow` does (QA 5.7 m7). `422 PIX_LIMIT_EXCEEDED` and
  `INSUFFICIENT_FUNDS` stay on the review with "Ajustar limite" (day or night by Brasília time).
- **Home and statement:** every focus reads `/v1/me` and `/v1/me/statement` again (so the
  balance changes after a Pix and after a hold is released); a held Pix shows as a card and as
  "Em análise" in the activity; HOME-02 filters Tudo, Entradas, Saídas, Em análise. Offline
  keeps the last balance with its time.
- **Security tab:** devices, logins and Pix limits are read-only. Untrust, "Não fui eu"
  (SEC-30), password, codes, privacy, limit changes and cancelling a held Pix open "Em breve".
- **Credit is deferred** to its own step: the Home "Empréstimo" action and tile open "Em breve".
- **`pix_burst`** now uses the same `PixFlow` client path (`sendOnce`, its own key per Pix,
  always tagged `pix_burst`).
- **Bank changes (small, tested):** `GET /v1/demo` gains `directives: bool` (declared by
  `BANK_DEMO_DIRECTIVES`, default `true`; the panel shows the line again) and OTP challenges
  gain `masked_phone` ("(11) •••••-0001") on GET, dispatch and attempts. After QA 5.7: `POST
  /v1/pix` and `POST /v1/credit/requests` answer a key that already booked from the booking
  first, and check signals freshness at the key's first event time.
- **Amount paste:** a paste (more than one character at once) replaces the amount and is read
  as reais; one above R$ 9.999.999,99 is refused with an error haptic, never cut short (QA 5.7
  m1, m2).
- **Open questions (defaults proposed):**
  1. New-account rule (Q-P1): the bank does not expose account age, so the amount screen tells
     *every* account when 24 h of Pix plus this one pass R$ 3,000. Default: as built until the
     bank adds `account_opened_at` to `/v1/me`, then only accounts younger than 30 days.
  2. ProtectedCard: "rosto cadastrado" and the "n de 4" score need data the bank does not give;
     the card says ok/basic/attention from location, rhythm and a phone trusted in the last 7
     days. Default: as built.
  3. Omitted for lack of a bank field: the Pix message, the statement search, scheduling
     ("Agendar" opens "Em breve"). Default: omitted.
  4. The amount pad has no comma key (cents first, as components.md §2.2); paste reads reais.
  5. Android back during a Pix challenge is not intercepted (same as the auth challenges).
  6. Recent recipients are kept in memory only (lost on restart), at most 5. Default: as built
     (no personal data at rest).
  7. Credit (5.8?) and the "Em breve" actions above: confirm the order for the next steps.
  8. (QA 5.7 m3) Android back during a deciding send, and the answerless case: pix.md asks
     for an automatic re-query after 30 s; the app shows "Ainda estamos confirmando" and a
     manual "Tentar de novo" (same key), and Android back is not intercepted while deciding
     (the send continues; the same draft resumes its key). Default: as built; an automatic
     re-query with the same key can follow.
  9. (QA 5.7 m9) Under policy v5 a `SECURITY_FLOOR_APPLIED` deny maps to `protection_mode`,
     so the person reads PIX-24 B ("Não conseguimos enviar agora… tente de novo em alguns
     minutos"), which invites a retry that the floor will deny again. Default: keep B until
     the bank maps the floor to its own category; the copywriter may want a variant.
  10. Copy: a released Pix without a release time reuses "Seu Pix foi liberado e enviado."
      (`a11y.pix.held_result_released`); a visible key such as "Liberado depois da análise."
      would read better. Default: as built until the copywriter adds one.
  11. A new Pix with a *different* recipient or amount while another send has no answer
      replaces that pending send (it is a different Pix the person chose). Default: as built.
- **PM decisions (2026-12-23):**
  - The Pix retry rule is approved: same key and body on every retry, and the one 422
    INVALID_APP_SIGNALS resend without signals under a new key.
  - Questions 1-6 and 10 are approved as built.
  - Q7: credit gets its own step. The "Em breve" actions come in this order: "Não fui eu"
    (SEC-30), cancel a held Pix, untrust a device, change limits.
  - Q8: block Android back and the iOS swipe while a send is deciding; keep the manual
    "Tentar de novo" (same key) rather than an automatic re-query. Follow-up.
  - Q9: a floor-only step-up or deny gets neutral copy instead of the protection-mode
    sentence (the copywriter writes it, and the bank maps the floor to its own category).
    Follow-up.
  - Q11: before a different Pix replaces an unanswered send, warn the person that the first
    one may have gone through. Follow-up.

## Implementation notes (5.7b, PM follow-ups of 2026-12-23)
- **Q8, back while deciding:** on PIX-12, while "Enviar Pix" is in flight or its send has no
  answer, the iOS swipe is off and Android back is swallowed (`useHoldWhileDeciding`). The
  manual "Tentar de novo" resends the same key; no automatic re-query. The explicit close
  still goes Home, and the same draft resumes its key.
- **Q9, the floor alone:** the bank maps a decision whose only code is
  `SECURITY_FLOOR_APPLIED` to `why_category = security_floor` (a binding stays
  `new_device`; any other code wins as before; the other six categories are unchanged). The
  challenge shell shows `common.why.security_floor`; a deny shows PIX-24 `floor`
  (`pix.denied.floor.*`): calm (no red, no error haptic), no separate "Seu dinheiro continua
  na sua conta." (the body says it), no "Tentar de novo", only "Falar com a gente" (no "Não
  fui eu"). A failed challenge stays C. Unknown categories still read as `protection_mode`.
  PM decision (same day): the sentence must hold under any policy, not only `policy-v5`, so
  it reads "Esta é uma confirmação de rotina para este Pix." / "This is a routine
  confirmation for this Pix." Outside a Pix (a login challenge) the app keeps the
  `protection_mode` sentence for this category, since the copy names a Pix.
- **Q11, replacing an unanswered send:** after PIX-10 "Continuar", a draft with a different
  recipient or amount than a send still without an answer opens the `pix.pending.replace.*`
  dialog: "Fazer o novo Pix" opens PIX-12 for the new Pix under its own key, "Conferir o Pix
  anterior" opens the statement. The same recipient and amount resume the pending key without
  a dialog. After QA 5.7b M1 the pending send is parked, not dropped, until the new Pix may
  have reached the bank, so going back to the first Pix before sending the new one still
  resumes its key.
- **Q10, release note:** a released held Pix without `released_at` shows
  `pix.held.released_note` ("Liberado depois da análise.") as a visible line on PIX-21.
- **PM decisions on the 5.7b points (2026-12-23):**
  - A floor-only decision outside a Pix (login, onboarding) keeps the protection_mode sentence
    for now. The copywriter writes a routine sentence for these screens later. Follow-up.
  - A held Pix explained as `security_floor` shows the routine sentence. Kept as built.
  - The floor deny is calm (no red, no error haptic). Approved.
  - While a send has no answer, the close button still goes Home and keeps the pending send;
    only the swipe and Android back are blocked. Approved.
  - The close button also stays enabled while a send is in flight (QA 5.7b m1): closing
    cancels nothing, an answer that comes after it navigates nowhere, and the same Pix made
    again joins or resumes that send under the same key (the swipe and Android back stay
    blocked while deciding).

## Implementation notes (5.8, PM-approved 2026-12-26)
- **Operator API, existing endpoints only.**
  - `GET /ops/decisions` gains `origin`: `app` (marker `source = device`), `scenario` (the
    demo panel) or `other` (no app signals, or a marker that cannot be read). The in-memory
    log and the Postgres query share one definition (tested against each other). Each row gains
    `app_source` (`device`, `scenario` or `null`) and `app_scenario`.
  - `GET /ops/decisions/{event_id}/trace` keeps `app_scenario` and gains `app_signals` (or
    `null` when the event had none): `schema_version`, `source`, `scenario`;
    `location_recorded` and `wifi_network_recorded` (booleans: the event holds a 0.1° cell or a
    `wifi:` network id, never the values); the app reason codes in the active decision (none
    while `rules-v4` is shadow only); `shadow` with the `rules-v4` results (`score`,
    `weights`, `typing_measured`, `sample_size`, `baseline_available`, `baseline_count`,
    `pix_count_1h` and the app codes that added points); and `glossary`, the pt-BR text of those
    codes.
  - Nothing new is written to the audit. The section reads the marker, the event and
    `shadow_score.app_rules`, which already exist.
- **Left out on purpose.** The cadence z-score (behavioral biometrics, §7) stays in the audit
  only; `TYPING_CADENCE_ANOMALY` says whether the rhythm was anomalous. No cell, network id,
  Wi-Fi hash or cadence mean reaches the browser. A test posts real-shaped SYNTHETIC signals
  and checks the list and trace bodies.
- **Dashboard.**
  - A "DEMO · <scenario>" badge appears in the decisions list, on the trace and on the case (§3
    says case and trace). On the trace and the case, a note explains that the demo panel generated
    the event with SYNTHETIC data and that it is kept out of learning (baseline, features,
    backtests, agents).
  - The badge is text, so it does not rely on colour. It is neutral (mono, dashed outline) because
    amber means a deadline in ADR-0042, so it does not copy the app's yellow hazard banner.
  - Rows with `source = device` show a neutral "App" tag.
  - The "Origem" filter offers App / Cenário (demo) / Outros.
  - On the trace, an "App signals" panel shows the facts above, the app codes with their text,
    and the shadow score with "provisional weights".
  - The glossary gains two terms, and the decisions and trace screens gain one help point each.
    Every text is in both pt-BR and en-US.
  - Playwright covers it: a tour with the mock API filters by scenario and opens the DEMO
    trace, and axe checks both new screens in both themes.
- **Glossary.** pt-BR and en-US entries for the 8 app codes, grouped as "Scorer v4 (shadow
  only)" like v2/v3. The device codes say "self-reported; it does not replace the device
  provider". `PIX_VELOCITY_1H` says it is the orchestrator's own count.
- **Leak review (finding, pre-existing; guard added after QA 5.8 M1).** The local inspection
  page (`/inspect/api/decisions/{event_id}`, ADR-0007) returns the whole audit payload with no
  authentication, including `event.location` (the 0.1° cell), `event.network_id`
  (`wifi:<hash>`) and the shadow `subject_features` (`networks_90d`). It is mounted only with
  `AAO_INSPECT_ENABLED=true`, and the API now refuses to start with it when
  `AAO_ENVIRONMENT=production` (`InspectForbiddenError`, like the demo directives' guard). It
  is not the operator dashboard. The lake's `network_id` and `geo_lat`/`geo_lon` are by design
  (§7).
- **`PIX_VELOCITY_1H` without app signals.** The code is server-side (5.2b), so it can fire in
  the shadow for a Pix that sent no app signals. Such a trace has no "App signals" panel
  (`app_signals` is `null`), and the code shows only in the shadow step's reason codes.
- **Open questions (defaults proposed):**
  1. *Which sections the app sent and the permission states are not audited.* The marker keeps
     only `schema_version`/`source`/`scenario` (5.2a, PM-approved), so the panel shows what
     those sections produced and says the rest is not recorded. Default: add a `sections` map
     to the marker in a small follow-up: per section `present`/`null`, plus `geo.permission`
     and `network.kind`, never a value. Trade-off: the marker grows beyond the approved three
     fields, and rows written before the follow-up show "not recorded".
  2. *Cadence z-score to analysts.* Default: keep it out; the reason code is enough.
     Trade-off: an analyst cannot see how far from the baseline the rhythm was.
  3. *Points per app code in the shadow.* The audit keeps which app codes fired, not their
     points. Default: show the shadow score and "provisional weights" only. Alternative: read
     the points from the versioned `rules-v4` weights (a replay, as the case's score breakdown
     does).
  4. *DEMO badge look.* Default: neutral mono with a dashed outline, not the app's yellow
     hazard stripes (amber means a deadline on the dashboard).
  5. *Scenario name.* Default: the raw id (`new_wifi`), the same as the app's banner and the
     panel's log; human labels would need copy.
  6. *"App" tag on real app events in the list.* Default: shown, so the origin filter's values
     are visible in the rows.
- **PM decisions (2026-12-26):** open questions 2-6 are approved as built. Q1 is approved:
  the audit marker gains a `sections` map (present or null per section, the location permission
  and the network kind, never a value), in a small follow-up PR; older rows show "not recorded".

## Implementation notes (5.8b, PM decision Q1 of 2026-12-26, PM-approved 2026-12-26)
- **Audit-marker contract.** The decision's `app_signals` audit section is now:

  ```json
  {
    "schema_version": "app-signals-v1",
    "source": "device | scenario",
    "scenario": "<demo scenario id> | null",
    "sections": {
      "device": "present | null",
      "location": "present | null",
      "network": "present | null",
      "typing": "present | null",
      "touch": "present | null",
      "location_permission": "granted | denied | unavailable | null",
      "network_kind": "wifi | cellular | offline | unknown | null"
    }
  }
  ```

  `location` is the contract's `geo` section. A section is `"present"` when the app sent the
  object, `null` when it was missing or `null`. `location_permission` is `geo.permission` and
  `network_kind` is `network.kind` (`offline` is the contract's value for "no network"); both
  are `null` when their section was not sent. Never a value: no geohash, Wi-Fi hash, ids,
  counts, means, standard deviations, sample sizes, OS or app version, platform or typed field
  (a property-style test over varied SYNTHETIC payloads checks that every leaf is one of the
  contract's enum values, `"present"` or `null`).
- **Append-only.** Rows written before 5.8b keep the three-field marker; nothing is rewritten.
- **Trace.** `GET /ops/decisions/{event_id}/trace` → `app_signals.sections`: `device`,
  `location`, `network`, `typing`, `touch` as `"present"` or `"absent"`, `location_permission`
  and `network_kind` (or `null`). `sections` is `null` for an older row. A state outside the
  enums is dropped to `null`, so no free text from a row reaches the browser.
- **Dashboard.** The App signals panel replaces the "not kept in the audit" note with "Seções
  enviadas pelo app" / "Sections sent by the app": each section sent or not sent, the location
  permission and the network kind ("seção não enviada" when that section is absent), or "não
  registrado" / "not recorded" with a short reason for an older decision. pt-BR and en-US;
  axe covers a trace with and without sections, both themes.
- **Other readers, unchanged.** The `origin` filter and the list rows read `source` and
  `scenario` only (Postgres parity tested with 5.8b markers); the lake row keeps
  `app_scenario` only (no new column); the explainer's facts keep `app_scenario` only, so the
  LLM path gains nothing (§7; tested).
- **PM decisions (2026-12-26):**
  - The marker stores `null` for a section not sent, and the trace shows `"absent"`. Approved.
  - The sections are not exported to the lake for now. Approved.
  - The panel copy is approved: "enviada" and "não enviada", "seção não enviada", and "não registrado".
- **QA 5.8b:** a corrupt row with a non-string permission or network kind no longer crashes the
  trace; the value is dropped to `null`. An odd presence state still reads as "absent".

## Alternatives
- **The app calls the orchestrator directly:** the API key would ship in the app, and the
  orchestrator would need customer auth. Rejected by decision A.
- **Raw sensor data to the server:** richer models, but it moves raw biometrics and precise
  location off the phone (rules 9 and 10). Rejected.
- **The bank backend as a package inside the orchestrator:** less to run, but it couples a
  consumer to the core and blurs the trust boundary.
- **New top-level event fields instead of `app_signals`:** flatter, but it mixes one
  consumer's SDK with the generic contract, and it cannot be versioned as one unit.
- **Native apps (Swift, Kotlin):** better sensor access, but two codebases and store builds.
  Rejected by decisions E and the stack choice.
- **ML from day one:** no labeled app data yet, and it is not explainable at the start.
  Rejected by decision F, with ML later.
- **Baseline in the lake feature store:** reuses ADR-0015, but it is batch and would miss the
  live demo. Kept for the backtest side only.
