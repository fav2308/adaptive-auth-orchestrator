# Changelog
All notable changes follow [Keep a Changelog](https://keepachangelog.com/) and SemVer.

## [Unreleased]

### Added
- Phase 5 (in progress):
  - ADR-0052 (Accepted, open questions 1–18 at their defaults): simulated bank app, bank backend and derived device signals;
    Phase 5 section in the PRD; roadmap marks Phase 4 done and adds Phase 5
  - App signals `app-signals-v1` (ADR-0052, step 5.2a): optional `app_signals` on
    `POST /v1/decisions` (typing, touch, geohash, Wi-Fi hash, device facts; `extra="forbid"`
    at every level, strict ranges); `422 INVALID_APP_SIGNALS` without echoing values;
    `collected_at` at most 5 min before the event and the server clock (30 s skew), checked
    inside the idempotent run so retries replay; the geohash maps to `location` (0.1°) and is
    dropped, the Wi-Fi hash to `network_id` = `wifi:<hash>`, `422 CONFLICTING_CONTEXT` when
    either is also sent directly; the signals never enter the audit, the lake or the
    idempotency store (the fingerprint hash covers them); the audit `app_signals` section keeps
    `schema_version`, `source` and `scenario`; lake column `decisions.app_scenario` and trace
    field `app_scenario`; feature materialization (and so backtests, the optimizer and the
    investigator) skips demo scenario events
  - Consumer registry `demo` flag (migration 0020, default false) and the SYNTHETIC consumer
    `bank-app` (`CC-5500`, `digital-bank`, R$ 2,000/month, `login`, `pix`, `credit_request`,
    `profile_change`, `demo = true`) with a public demo API key
  - Scorer `rules-v4` in shadow (ADR-0052, step 5.2b): `rules-v3` plus the app-signal rules
    `TYPING_CADENCE_ANOMALY` (|z| >= 3 against the customer's baseline, K = 5),
    `TYPING_PASTED_CREDENTIAL`, `BEHAVIOR_NO_BASELINE`, `BEHAVIOR_BASELINE_UNAVAILABLE`,
    `WIFI_NEW_NETWORK`, `APP_DEVICE_EMULATOR`, `APP_DEVICE_ROOTED` (both also switch
    `HABITUAL_CONTEXT` off, never a hard block) and `PIX_VELOCITY_1H`; weights PROVISIONAL
    until the backtest; replaces v3 as the shadow scorer; the active scorer and every policy
    are unchanged (tested); `shadow_score.app_rules` keeps results only; `rules-v4` in the
    backtest CLI (scores like v3 until the lake has app signals)
  - Port `BehaviorBaselineStore` with Redis (layout `cadence-v2`) and in-memory adapters: last
    20 typing samples per customer and field, one sample per event, 90-day idle TTL; read
    alongside enrichment under `AAO_BASELINE_TIMEOUT_MS` (20 ms, in the SLA budget); fed in the
    background after the decision by an `allow`, or by a step-up once its challenge passes
    (held under the challenge id, refused after its expiry); erasure also deletes held
    samples; never fed by deny, review, pasted or scenario events
  - `PixVolumeStore.count` (Pix in a window) for `PIX_VELOCITY_1H`
  - Demo scenario guard (ADR-0052 §3): `AAO_DEMO_SCENARIOS` (refused at startup with
    `AAO_ENVIRONMENT=production`), a `demo` consumer, and directives that can only add risk
    (`steer_device`, `steer_sim`; wiring into the simulators is step 5.3)
  - LLM decision facts carry `app_scenario` so agents can tell demo cases apart
  - feat(bank): Orla, the simulated bank backend (ADR-0052, step 5.3), in `bank/` as its own
    service (package `bank_sim`, own pyproject, database `bank`, SQL migrations, Dockerfile,
    tests; a test fails if it imports `orchestrator`); consumer `bank-app` over HTTP only.
    Onboarding from a synthetic identity pool (`profile_change`), login with password and an
    install-bound device credential (at most 2 installs, replace flow; a new install is a
    `profile_change`), opaque sessions stored as SHA-256 with a 10-minute idle timeout, the
    challenge relay, Pix (allow, step-up, deny, review with the amount held; no decision is a
    deny), credit simulation and request (`credit_request`), security center reads, six
    customer-safe `why_category` values (never reason codes), an append-only ledger, login
    record and event log, `Idempotency-Key` on every state-changing call (`event_id` =
    UUIDv5 of the key, forwarded), argon2id passwords, and demo-only endpoints and OTP code
    (`BANK_DEMO`, refused in production). 5 SYNTHETIC customers, 20 onboarding identities
  - feat: demo scenario directives wired into the simulators (step 5.3): `travel` steers the
    device simulator, `sim_swap` the SIM simulator, behind the 5.2b guards; real adapters
    never read them (`SteerableDeviceProvider`, `SteerableSimSwapProvider`); the audit gets a
    `demo_directive` section when one applies
  - feat: pinned simulator profiles for the bank's pseudonymous ids (`bank-dev-*` clean
    device, `bank-cust-*` no SIM change, `bank-cust-5` a 10-day-old account, onboarding
    subjects 101–120 without an enrolled face) via longest-prefix `prefix_profiles`
  - test: OpenAPI snapshot of the 5 orchestrator operations the bank calls
    (`bank/tests/contract/orchestrator_openapi.json`); the orchestrator suite fails on drift
  - chore: compose `bank` service (port 8100) with `AAO_DEMO_SCENARIOS=true` and
    `AAO_SHADOW_SCORING=true` on `api`; `bank` role and databases in the Postgres init script;
    `make bank-install`, `make bank-test`, `make bank-up`; CI job `bank`
  - feat(mobile): the Orla app base and login end to end (ADR-0052, step 5.5), in `mobile/`
    (Expo SDK 58, React Native 0.88, TypeScript strict, React Navigation native stack, Expo Go
    only): designer tokens and the Orla mark in react-native-svg (wordmark outlined), Inter and
    JetBrains Mono bundled, the copywriter's pt-BR/en-US files with ICU; a typed bank client
    (one `Idempotency-Key` per user action, reused on retry; errors mapped to copy, never shown
    raw; in-memory session with the 10-minute idle and 12-hour limits); the install credential
    (`install_id`, 32-byte `device_secret` in expo-secure-store, `device_secret_sha256` at
    login); screens for splash, welcome, the demo customer picker, password, binding and
    "replace which phone", the OTP/face/password challenge (demo OTP code and synthetic face
    captures in demo-styled blocks), the calm 503, denied, review and a minimal Home with the
    hidden-balance toggle; no `app_signals` sent yet (typed builder ready for 5.6); Jest +
    Testing Library (213 tests, 90% coverage floor on statements, branches, functions and lines; CI also scans the exported bundle for API keys); `make mobile-install`, `make mobile-check`,
    `make mobile-start`; CI job `mobile`
  - feat(mobile): on-device sensors and `app-signals-v1` (ADR-0052, step 5.6, notes proposed
    for PM approval): typing cadence on the login PIN pad (timestamps of length changes only;
    the hook is ready for the Pix amount pad), touch cadence (tap timestamps, never
    coordinates), a 5-character geohash encoded on the phone from one when-in-use fix,
    `wifi_hash` = HMAC-SHA256(per-install salt, SSID)[:16] (salt in expo-secure-store, never
    sent), device flags from expo-device and the manifest; a client allowlist that mirrors the
    server model (keys, ranges, cross-field rules, freshness) and drops a bad section to `null`;
    `app_signals` on login, binding and account opening (`AuthFlow.openAccount`, ready for the
    onboarding screens) and on the Pix call
  - feat(mobile): consent and permissions: ONB-02 privacy (with `onb.privacy.retention`) once per
    install, ONB-11 location and ONB-12 rhythm explainers before any OS dialog, after the first
    login or binding; SEC-40 "O que lemos do seu celular" with the location, Wi-Fi and rhythm
    switches and "what was sent on the last access" (the exact derived values, in memory only);
    a denied permission sends `null`/`denied` and never blocks
  - feat(mobile): the demo scenario panel DEMO-01 (only when the bank reports demo mode; long-press
    on the mark, 7 taps on the version, an accessibility action): `travel` (fixed far cells),
    `new_wifi`, `sim_swap`, `pix_burst` (5 real Pix to a SYNTHETIC key) and `new_device`, every
    event tagged `source: "scenario"`; a persistent DEMO banner above every screen; the event
    log from `/v1/demo/events` with "efeito no shadow" and links to the dashboard's decision
    explorer; switch customer and a typed-RESET wipe
  - feat(mobile): haptics (pad keys, bound phone, panel) and one 4 pt shake with an error haptic
    on a wrong password or code, skipped with reduced motion
  - fix(mobile): `EXPO_PUBLIC_BANK_URL` was never read on a phone (Expo inlines only literal
    `process.env.EXPO_PUBLIC_*` reads); new `EXPO_PUBLIC_DASHBOARD_URL` and
    `EXPO_PUBLIC_DEMO_PANEL`
  - fix(mobile): QA round on 5.6: nothing is measured before ONB-02 and ONB-12, and no
    location fix or Wi-Fi hash before ONB-11 even with the OS permission granted (ADR-0052 §7);
    a running `pix_burst` stops on off or a scenario switch and its Pix are always tagged
    `pix_burst`; the panel's taps are dropped on swipe-down and Android back; the DEMO banner has
    a 48 pt target; `collected_at` follows the bank's `Date` header, and a 422
    `INVALID_APP_SIGNALS` or a stale 503 retry is resent once without `app_signals` under a new
    key (signals never fail a request, ADR-0052 §5)
  - test(mobile): geohash and HMAC known vectors, cadence statistics, the allowlist, the builder
    (permissions, switches, scenarios, salt), the Expo adapters, the new screens, and end-to-end
    flows including a privacy test that no coordinate, SSID or keystroke reaches a request
    body or a log (411 tests, coverage 97% statements, 94% branches)
  - feat(mobile): tabs and Pix end to end (ADR-0052, step 5.7, notes proposed for PM
    approval): Início, Pix, Segurança, Você (SEC-40 moves to Segurança; the version line, sign
    out, appearance and language to Você); Pix key lookup, cents-first amount pad with
    `pix_amount` cadence, review and confirm with `app_signals`; one `Idempotency-Key` per
    confirm, reused by "Tentar de novo" after any answerless failure (stale signals are never
    dropped on a Pix retry; only a 422 `INVALID_APP_SIGNALS` is resent without them under a new
    key); every outcome: sent and a SIMULADO receipt, the challenge shell with the Pix context
    and the masked phone, PIX-24 variants by what happened, a held Pix with "Resposta até
    HH:MM", the amount reserved and polling with backoff until released, denied or expired;
    limit (day/night) and balance refusals; the new-account review rule told up front;
    Home balance and recent activity refreshed on every focus, the held card, the statement
    with filters; Security devices, logins and Pix limits (read-only, other actions "Em
    breve"); `pix_burst` sends through the same Pix client. Credit is deferred
  - feat(bank): `GET /v1/demo` says `directives` (`BANK_DEMO_DIRECTIVES`, default true) and OTP
    challenges carry `masked_phone` on GET, dispatch and attempts
  - fix(mobile): QA round on 5.7: the Pix key is made when the review opens and a second
    confirm in flight sends nothing (two fast taps booked two Pix); an unanswered send locks
    "Alterar" and is resumed, same key, by the same recipient and amount; a paste replaces
    the amount and one above the maximum is refused; a held Pix the bank no longer finds shows
    an unknown state; no made-up release time; the amount screen uses the bank-corrected
    clock; a `pix_burst` Pix resent after a 422 keeps its scenario tag
  - fix(bank): a Pix or credit request whose key already booked is answered from the booking
    before the funds, limit and signals checks, and signals freshness is judged at the key's
    first event time (a booked Pix whose answer failed could be booked twice)
  - test(mobile): PixFlow idempotency and outcomes, the held-Pix poller, key detection,
    periods, statement rows, the amount pad, every Pix screen, the tabs and Pix end to end
    through the navigator against a fake bank
  - feat(bank): `why_category = security_floor` for a decision whose only reason is
    `SECURITY_FLOOR_APPLIED` (a binding stays `new_device`; ADR-0052 5.7b, PM Q9)
  - feat(mobile): Pix follow-ups of 5.7 (ADR-0052 5.7b): no iOS swipe or Android back on the
    review while a send is in flight or has no answer (Q8); the floor-only category reads
    "Esta é uma confirmação de rotina para este Pix." and a floor-only deny shows the neutral
    PIX-24 floor variant, with "Falar com a gente" only (Q9); a different Pix over an
    unanswered send asks first, "Conferir o Pix anterior" opens the statement (Q11); a
    released Pix without a release time shows "Liberado depois da análise." (Q10); copy synced
  - feat(web,ops): the operator dashboard shows the app's signals (ADR-0052, step 5.8, notes
    proposed for PM approval): `GET /ops/decisions` gains `origin=app|scenario|other` (from the
    audit marker; Postgres mirrors the in-memory filter) and each row `app_source` and
    `app_scenario`; the trace gains `app_signals` (marker, location cell and Wi-Fi network
    recorded yes/no, the shadow `rules-v4` app results without the cadence z-score, the app
    reason codes with their pt-BR text). The dashboard shows a "DEMO · <scenario>" badge in
    the list, the trace and the case, with a note that the event came from the demo panel and
    is kept out of learning; an "App signals" section on the trace; an "Origem" filter; two
    glossary terms and help points, in pt-BR and en-US. No signal value (cell, network id,
    hash, cadence) reaches the browser (tested)
  - feat: pt-BR (`REASON_GLOSSARY`) and en-US glossary entries for the 8 app reason codes
  - feat(audit,web): the audit `app_signals` marker gains `sections` (ADR-0052, step 5.8b,
    Q1 of the 5.8 notes approved 2026-12-26): `device`, `location`, `network`, `typing`,
    `touch` as `"present"` or `null`, plus `location_permission` and `network_kind` (the
    contract's enums, `null` when that section was not sent); never a value. Append-only:
    older rows keep their three-field marker. The trace's `app_signals.sections` reads it
    (`present`/`absent`, unknown states dropped to `null`; `null` for older rows), and the
    dashboard's App signals panel lists each section, the permission and the network kind,
    or "não registrado" / "not recorded" for older decisions (pt-BR and en-US, axe-clean).
    The lake row, the `origin` filter and the explainer's facts are unchanged (tested)
  - feat(mobile,demo): the Orla demo video (step 5.9). `docs/assets/orla-demo.mp4` (en-US),
    `orla-demo.pt-BR.mp4` (about 85 s each, H.264, 30 fps, under 4 MB) and a GIF of each
    for the README: the app in a phone frame and the dashboard side by side, with captions,
    a title card and an end card, all SYNTHETIC. `make demo-video` records them headless on a
    real local stack (orchestrator in memory mode with policy-v5, demo scenarios and shadow
    scoring; bank in demo mode; the dashboard's build; Playwright screencast, ffmpeg).
    The app gains an Expo web target for recording only: `react-dom`, `react-native-web`,
    `@expo/metro-runtime` at the SDK 58 pins, and `*.web.ts` files that only the web bundle
    uses (no sensors, so every section is null; an in-memory secure store; no haptics). The
    phone bundle and its behaviour are unchanged; no key in the web export (checked)
  - feat(demo): a second Orla demo video with the `sim_swap` scenario (step 5.9 follow-up),
    `docs/assets/orla-demo-simswap.mp4` (en-US) and `orla-demo-simswap.pt-BR.mp4`, no GIF.
    The carrier reports a SIM swapped 1 day ago (the scenario's directive), so the same
    R$ 1,500.00 Pix asks for a face check instead of a WhatsApp code, and the trace shows the
    SIM check (`excluded_factors` `otp_sms`, `otp_whatsapp`) and `SIM_CHANGED_RECENTLY`.
    `DEMO_VIDEOS=new_wifi,sim_swap` (default both) picks the variants, `DEMO_ASSETS` the output
    folder; captions per variant in `demo/captions.mjs` (the `new_wifi` ones unchanged)
  - fix(demo): QA of 5.9. The recorder checks that every port in 8910-8950 is free before it
    starts a service and aborts otherwise, aborts when a service it started exits early,
    stops on SIGHUP like SIGINT and SIGTERM, and sends SIGKILL to a process group still alive
    4 s after SIGTERM. `mobile/scripts/no-keys.js` fails when it scans no file (no argument,
    a missing path or an empty folder), with a Jest test. The README lists what a re-run needs

### Security
- fix(bank): QA findings on 5.3 (ADR-0052 5.3 notes, migration `0002`): the device
  credential is stored as an HMAC under `BANK_DEVICE_KEY` and cleared from pending rows once
  they end (installs bound before are unbound and bind again); the daily Pix limit is
  checked again under the customer's lock when the money moves, step-up Pix included
  (`result = limit_exceeded`); a retry after a crash past the booking answers from the
  recorded operation; password attempts are counted atomically before argon2; an outcome
  outside the contract is no decision (503 or deny); logout replays its 204; fraud and
  denying-floor codes rank as `protection_mode`; a challenge-originated credit review without
  an orchestrator case ends denied (`not_reviewed`); the pickers exist only in demo mode;
  sessions have a 12-hour absolute lifetime; an idempotency takeover refreshes its claim, and
  a replay never hands back an ended session (`401 SESSION_EXPIRED`)
- feat(bank): outstanding credit reduces the available limit (PM, 2026-12-23):
  `GET /credit/offer` returns the remaining limit, a request above it answers
  `422 CREDIT_OUT_OF_RANGE`, and the limit is re-checked under the customer's lock at booking,
  challenge completion and review release (`result = limit_exceeded`); ADR-0052 5.3 notes
  PM-approved 2026-12-23
- `app_signals.source=scenario` is refused with `422 INVALID_APP_SIGNALS` unless the consumer
  has `demo = true`, `AAO_DEMO_SCENARIOS=true` and the environment is not production (QA
  finding M1 on 5.2a: an end user could otherwise opt their events out of learning)

## [0.1.0] - 2026-12-21
First release. Release notes: [`docs/releases/v0.1.0.md`](docs/releases/v0.1.0.md).

In short:
- Every login, Pix and credit event gets a deterministic decision: a risk score, a versioned
  policy and the cheapest factor that meets the required assurance level. There is no LLM in
  the decision path; p95 stays under 300 ms.
- Every cost is attributed to the consumer that triggered it.
- Out-of-band agents explain decisions and give an opinion on review cases.
- The operator dashboard serves analysts and FinOps, in pt-BR and en-US.
- The customer's CPF is optional. It is stored sealed, searchable by exact match, and shown
  masked only.
- Images are published to GHCR, with a self-hosting runbook.

### Added
- Phase 4 (done):
  - Operator access (ADR-0038): operator keys `aaop_...` with role `analyst` or `finops`, hash
    only, append-only (migration 0016); `operators create|revoke|list|seed-demo`; SYNTHETIC demo
    keys per role; `GET /ops/me`; `require_role` dependency (401 without a valid key, 403 with
    the wrong role)
  - Operator API (ADR-0039): `GET /ops/showback` (every cost center, JSON or CSV, spend of
    unregistered cost centers included), `GET /ops/llm-costs`, `GET /ops/reviews` (queue by
    deadline, `deadline_passed`), `GET /ops/reviews/{event_id}` (facts, cached explanation),
    `POST .../opinion` and `POST .../verdict` with `Idempotency-Key`; the reviewer comes from
    the operator key
  - Operator dashboard skeleton `web/` (ADR-0040): Next.js + TypeScript as a BFF (the operator
    key stays on the server), pt-BR/en-US switch saved in a cookie, role home pages, explained
    errors, `/api/health`; ESLint, typecheck, Vitest and a CI `web` job; compose services
    `web-finops` (localhost:3100) and `web-analyst` (localhost:3101); `make web-install`,
    `web-dev`, `web-check`
  - Showback screen (`/showback`, role `finops`): month picker in Brasília time, totals, cost
    center × category matrix (exact decimal sums, no float), budget bars with the 80% and 100%
    marks and alerts, unregistered spend, line detail by consumer/use case/item/price version,
    CSV export through the server (`/showback/export`), LLM cost by agent; role navigation;
    a clear message when the role may not see a screen
  - Review queue screen (`/reviews`, role `analyst`): cases by Pix deadline with the time left
    or passed, case detail (decision facts, reason codes in the reader's language, signals,
    cached explanation), the agent's opinion on request shown as a suggestion with evidence,
    and a verdict form that never preselects the agent's recommendation; the verdict is
    recorded through a server action with a server-made `Idempotency-Key`, and the reviewer is
    the operator of the key; a late verdict is said not to release the held Pix
  - Guided tour per role (ADR-0041, driver.js): one tour per screen (analyst: home, queue,
    case; finops: home, showback) that opens on the first visit and is remembered per role and
    tour version; a "Guided tour" button replays it; arrows and Esc; texts from the PRD and
    ADRs in both languages; "How it works" panel on every screen and a `/glossary` page;
    Playwright tests of both tours against a mock operator API (`make web-e2e`, CI)
  - Dashboard redesign, step D1: design system (ADR-0042). Colour tokens with a dark and a
    light value and one meaning per hue (blue action, amber deadline, red fraud/over budget,
    green ok, lilac for what an agent wrote); dark, light and system themes saved in a cookie;
    an app shell with a sidebar (environment badge, operator card, the role's screens, theme
    and language switches) and a breadcrumb bar with the tour button; Inter and JetBrains Mono
    self-hosted; queue summary (in the queue, deadline running, deadline passed, with an
    opinion); verdict options as cards that mark the agent's suggestion without choosing it;
    skip link; Playwright checks of navigation, the theme cookie and the skip link
  - Dashboard redesign, step D2: command palette and keyboard shortcuts (ADR-0043). ⌘K /
    Ctrl+K opens a palette with the role's screens, actions (tour, shortcuts, theme,
    language) and a server-side search with the operator key: the analyst finds cases by
    event id prefix, consumer, use case or reason code (a full event id opens the case),
    FinOps finds cost centers of the current month. Shortcuts: `?` help, `g` + key to go to a
    screen, `t` tour, `j`/`k` in the queue, `1`/`2`/`3` choose a verdict option without
    recording it, `[`/`]` change month in the showback
  - Dashboard redesign, step D3a: case context for the review desk (ADR-0044). The case detail
    carries `score_breakdown`, the points of each rule recomputed from the decision's signal
    snapshot with the deterministic scorer (only when it reproduces the recorded score and
    reason codes); `GET /ops/reviews/{event_id}/history` lists the subject's earlier decisions
    from the audit log (outcome, score, codes, value, same device or not, verdict), with a
    summary, for pending cases only and without subject or device ids; migration 0017 adds the
    partial expression index `ix_audit_event_subject`
  - Dashboard redesign, step D3b: case desk v2 (ADR-0044). The case sits beside the queue;
    a held Pix shows a live countdown (red under 5 minutes, announced once); "Why the score
    is N" shows each rule's points and the policy's rules apart, or only the recorded reasons
    when the score cannot be replayed; the customer's history lists earlier decisions with
    verdicts; the verdict is recorded only from a confirmation dialog (⌘/Ctrl+Enter opens it)
    and the next case opens afterwards, with the confirmation of the one just recorded
  - Dashboard redesign, step D4a: decision explorer API (ADR-0045). New decisions record
    `timings_ms` per stage (enrichment, scoring, policy, rules, shadow); `GET /ops/decisions`
    searches decisions by use case, outcome, consumer, cost center, reason code, score and
    time, most recent first with keyset pages; `GET /ops/decisions/{event_id}/trace` shows the
    decision stage by stage with time and billed cost per step (provider calls, rules, factor
    estimate, shadow). Analyst and FinOps; no subject or device id
  - Dashboard redesign, step D4b: decision explorer screens (ADR-0045). `/decisions` for both
    roles (`g d`): filters by period, use case, outcome, consumer, cost center, reason code and
    score, kept in the URL; time, cost and flags per decision; older pages. `/decisions/{id}`:
    timeline of stage times with providers in parallel, then each step with status, reason
    codes, facts and cost events. The case desk links to its decision's trace. The browser
    tests wait for `<html data-shortcuts="ready">` before pressing keys
  - Dashboard redesign, step D5a: overview API per role (ADR-0046). `GET /ops/overview/analyst`
    (`days` 1–31): queue health (pending, live, urgent and passed deadlines, oldest case),
    verdicts per day, late verdicts and agreement with the case-review agent, decision outcome
    mix. `GET /ops/overview/finops` (`period`): month spend vs budget, daily spend, burn rate
    and a linear month-end projection, frictionless rate and the North Star, secured
    authentications per BRL spent. Migration 0018 adds the time indexes it reads through
  - Dashboard redesign, step D5b: the home page of each role opens on its overview (ADR-0046).
    Analyst: queue now, verdicts per day, agreement with the agent, next cases, outcome mix.
    FinOps: North Star, month spend vs budget, pace per day, month-end projection, frictionless
    rate, spend per day against the budget's pace, cost centers closest to their budget. Every
    chart has a table view
  - Dashboard redesign, step D6a: cost explorer API (ADR-0047). `GET /ops/costs` (`period`):
    spend per day by category, every cost center's daily spend with its burn rate, forecast and
    overrun status (`reached`, `forecast` with the day, `within`, `no_budget`), and cost per
    item (events, total, average per event, share). New port method `CostLedger.daily_costs`
  - Dashboard redesign, step D6b: cost explorer on the showback page (ADR-0047): spend per day
    stacked by category, forecast per cost center with its overrun day in words, cost per item
    with the average per use and share of the month; every chart has a table view
  - Dashboard redesign, step D7a: read-only policy API (ADR-0048). `GET /ops/policies` (both
    roles): per use case the policy's bands, fail-safe and high-value rules, the security
    floor and the effective bands after it; the policy-wide rules; with a shadow version, the
    score ranges whose outcome would change. No route writes a policy
  - Dashboard redesign, step D7b: policy viewer `/policies` (both roles, `g p`; ADR-0048):
    per use case the bands with the floor as a 0–100 ribbon plus a table, the floor, the
    fail-safe and high-value rules; the policy-wide rules in words; with a shadow, the score
    ranges, settings and rules activating it would change. Read-only
  - Dashboard redesign, step D8: tour v2 (ADR-0049). Home gains the palette and overview
    steps, the case gains the history, showback gains the cost explorer; decisions, trace and
    policies get their own tours and help panels. axe-core audit of every screen per role and
    theme (WCAG 2.2 AA) in CI; fixed keyboard access to scrolling tables and a contrast issue
  - Publishing, step 7 (ADR-0050): a `vX.Y.Z` tag publishes the API and dashboard images to
    GHCR (amd64 and arm64, SBOM, provenance, attestation; the tag must match the code's
    version). `deploy/compose.yml` runs a published release without demo keys or database
    ports, with secrets in `deploy/.env`; `deploy/smoke.sh` tests it in CI on every pull
    request. Runbook: `docs/runbooks/self-hosting.md`. Removed a stray empty `dump.rdb`
  - Demo GIF, step 8: `make demo-gif` records a scripted walkthrough of both roles against the
    mock operator API (en-US, dark theme), played like a person: the pointer glides along a
    curve, search is typed key by key, pages scroll smoothly, each click ripples, a bubble by
    the pointer says what the operator is thinking, and captions explain each screen. Chromium's screencast keeps every repaint with its time, and ffmpeg
    turns it into `docs/assets/demo.gif` and `demo.pt-BR.gif` (about 80 s each; texts per
    language in `web/demo/script.ts`, screen labels from the dashboard's dictionaries; light
    theme on request), shown in the README
  - CPF search, step C1 (ADR-0051): optional `customer_document` (CPF) on
    `POST /v1/decisions`, validated by its check digits (`422 INVALID_CUSTOMER_DOCUMENT`
    before deciding, never echoed). It is kept out of the decision and the audit trail, in an
    append-only `customer_identity` table (migration 0019): AES-256-GCM sealed, with the
    consumer and subject as associated data, plus an HMAC-SHA256 blind index. Keys come from
    `AAO_PII_ENCRYPTION_KEYS` (rotation by key id) and `AAO_PII_INDEX_KEY`, required outside
    `environment=local` (`python -m orchestrator.cli pii-key`). The self-hosted compose, its
    smoke test and the runbook now require them
  - CPF search, step C2 (ADR-0051): `POST /ops/search` (analysts) takes a CPF or a case id
    (or its first 4+ hex digits) in the body. A CPF returns every decision of the customers
    linked to it, newest first, each marked `pending_review` if it is in the queue, with the
    CPF masked. A case id returns that decision. A CPF with wrong check digits is
    `invalid_cpf`, anything else `unrecognized`. Every CPF search appends a
    `customer_search` audit entry (operator, blind index, counts; never the CPF)
  - CPF search in the dashboard, step C3 (ADR-0051): for the analyst, Ctrl+K takes a CPF
    (masked as `000.000.000-00` while typing) or a case id and asks `POST /ops/search` from
    the server. The CPF's decisions show under "This customer's cases" with the CPF masked;
    a held case opens on the desk, a decided one on its trace. Wrong check digits and a CPF
    with no decisions are said in the palette. `GET /ops/reviews/{event_id}` adds
    `masked_cpf`, shown as a chip on the case. pt-BR and en-US; the mock API links a
    SYNTHETIC CPF for the browser tests
  - Demo GIFs, step C4: the analyst finds the held Pix by the customer's CPF (SYNTHETIC,
    masked as typed, then shown masked in the palette and on the case). `make demo-gif` now
    records the light theme by default (`demo.gif`, `demo.pt-BR.gif`); dark on request
    (`demo.dark.gif`, `demo.pt-BR.dark.gif`)
- Phase 3 (done):
  - SYNTHETIC lake generator (ADR-0013): seeded `auth_events` with signals and ground-truth
    fraud labels (account takeover, SIM swap, mule account, credit abuse), Parquet partitioned by
    day, DuckDB views; `python -m orchestrator.cli lake generate` and `make lake`
  - Incremental lake export from Postgres (ADR-0014): verified audit chain as the cursor,
    `audit_events`, `decisions`, `cost_events`, `factor_attempts`; crash-safe commit, divergence
    detection; `lake export`, `lake query`, `make lake-export`; `CostLedger.by_ids`
  - Behavioral feature store (ADR-0015): versioned `features-v1` per subject and device,
    point-in-time windows, computed with DuckDB from the lake and loaded into Redis with a TTL;
    `features materialize`, `features get`, `make features`; `AAO_FEATURE_TTL_HOURS`
  - Synthetic generator `synthetic-lake-v2`: capped activity, rarer legitimate phone changes
  - Scorer v2 in shadow (ADR-0016): v1 rules plus behavioral rules over `features-v1`, read
    concurrently with enrichment under a timeout; audit (`shadow_score`), lake and `/inspect`
    only, never the decision; `AAO_SHADOW_SCORING`, `AAO_FEATURE_TIMEOUT_MS`
  - Backtest engine (ADR-0017): replays the labeled lake through scorer+policy candidates with
    the API's decision code and point-in-time features; fraud/attack interception, friction and
    cost per use case and scenario; Markdown + JSON; `backtest`, `make backtest`; first report
    in `docs/backtests/`. Factor selection and fail-safe moved to `domain/finalize.py`
  - LLM port (ADR-0018): `LlmGateway` (consumer check, timeout, metering per attempt, `llm_call`
    audit without prompt text), `MaskedText`/`mask()` for CPF, CNPJ, e-mail, card, phone, CEP
    and long numbers; adapters `AnthropicLlm` (official SDK, adaptive thinking, refusal
    fallback) and `FakeLlm`; cost category `llm`; SYNTHETIC LLM prices
    `synthetic-llm-2026-12`; internal consumer `risk-platform` (CC-9100); `anthropic` dependency
  - Agent runtime (ADR-0019): LangGraph graphs around an `AgentSession` (LLM via the gateway,
    read-only tools, proposals); per-run limits (LLM calls, tokens, cost, tool calls, graph
    steps); append-only `agent_run` and `agent_proposal` written once with an `agent_run` audit
    entry (migration 0010); read-only lake tools that never see `label_*` columns;
    `LlmGateway.complete_metered`; `langgraph` dependency
  - Decision explainer (ADR-0020): `GET /v1/decisions/{event_id}/explanation` (internal audience)
    explains the caller's latest recorded decision from its facts and a reason-code glossary,
    one LLM call at low effort, checked for faithfulness (every reason code once, none
    invented), cached per decision and explainer version; billed to the caller;
    `AAO_LLM_BACKEND` (`off` / `fake` / `anthropic`), `AAO_LLM_TIMEOUT_S`; migration 0011
  - Case review with a human in the loop (ADR-0021): queue of `manual_review` decisions without
    a verdict; `case-reviewer` agent (decision facts + lake aggregates, counts only, high effort)
    suggests `fraud` / `legitimate` / `inconclusive` with evidence, billed to `risk-platform`;
    append-only `review_verdict` (one per decision, reviewer, masked notes, agreement with the
    agent; migration 0012); CLI `review queue | suggest | decide`; lake table
    `review_verdicts` with `label_verdict` (hidden from agents); per-agent fake templates
  - Policy optimizer (ADR-0022): `policy-optimizer` agent proposes new score bands for one use
    case (bounded: at most 20 scores, 2 strictness ranks, never weaker than the security floor;
    one retry with the violations), backtests base vs candidate with a read-only `backtest`
    tool, and registers a candidate without security regression as a **draft**
    (`<base>-opt-<hash>`, by `policy-optimizer`); never shadows or activates; billed to
    `risk-platform`; CLI `policies optimize`; `PolicyDrafts` port
- Rule fine-tuning (in progress):
  - Habitual context (ADR-0023): optional `network_id` (pseudonymous network fingerprint) and
    coarse `location` (0.1°) on `POST /v1/decisions`; `features-v2` with the subject's devices
    and first use, networks and habitual places; scorer `rules-v3` = v2 plus `HABITUAL_CONTEXT`
    (-20 points on login when the device has been bound 30+ days, the network was seen in
    90 days and the place is within 50 km; off on unknowns, device tampering and a rejected KYC,
    not on bureau fraud flags), now the shadow
    scorer; `synthetic-lake-v3` with networks and places; lake columns `network_id`, `geo_lat`,
    `geo_lon`; report `docs/backtests/2026-12-16-rules-v3.md`
  - Login fail-safe exception (ADR-0024): `policy-v3` = `policy-v1` with login
    `min_confidence` 0.5, so a bureau-only outage no longer degrades login (it still adds points
    and `BUREAU_SIGNAL_UNAVAILABLE`); a device outage still does. Registered as a draft by
    `policies seed`. Backtest: login friction 2.96% with `rules-v3` + `policy-v3`
  - Attack x factor matrix (ADR-0025): `attack-matrix-v1` says which factors each attack
    defeats; the backtest reports fraud *stopped* (denied, reviewed, or a factor that resists)
    next to *challenged or blocked*, plus the fraud value not stopped; the policy optimizer's
    gate also guards them. Report `docs/backtests/2026-12-16-attack-matrix.md`: 47.21% stopped
  - SIM check before an OTP (ADR-0026): port `SimSwapProvider` and simulator; `policy-v4` =
    `policy-v3` + `[sim_check] max_days = 7`; a SIM change in 7 days or no answer rules OTP out
    (`SIM_CHANGED_RECENTLY`, `SIM_CHECK_UNAVAILABLE`); billed to the consumer only when the
    carrier answers (`synthetic-sim-2026-12`); `synthetic-lake-v4` with the carrier answer;
    lake `decisions` gain `sim_check_status`, `sim_days_since_change`. Report
    `docs/backtests/2026-12-16-sim-check.md`: SIM swap value not stopped R$ 152k → R$ 0
  - Face on profile change and OTP suspension (ADR-0027): in `policy-v4` every profile change
    asks for face 1:1; without an enrolled face it goes to manual review (`FACE_NOT_ENROLLED`,
    port `FaceEnrollmentProvider`); a definitive face failure suspends OTP for the subject in
    every use case (`OTP_SUSPENDED_FACE_REQUIRED`) until a face passes or an analyst lifts it
    after manual analysis (`otp status`, `otp restore --by`); it never expires; append-only
    `otp_suspension_event` (migration 0013) written by the journal; challenge dispatch never
    sends an OTP to a suspended subject; backtest simulates suspensions (`otp_suspensions`,
    `legit_otp_suspended_events`). Report `docs/backtests/2026-12-16-profile-change-face.md`
  - New-account Pix limit (ADR-0028): `[new_account_pix_limit]` in `policy-v4` (account under
    30 days, rolling 24 h Pix over R$ 3,000 → `manual_review`, `NEW_ACCOUNT_PIX_LIMIT`); online
    counter `PixVolumeStore` (Redis sorted set per subject, in-memory locally) counting Pix
    allowed or stepped up; unknown age counts as new, an unreadable counter sends a new account
    to review (`NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE`); `AAO_PIX_VOLUME_TIMEOUT_MS`. Report
    `docs/backtests/2026-12-16-new-account-pix-limit.md`: mule value not stopped R$ 220k → R$ 35k
  - Shadow policy on the full decision path (ADR-0029): factor selection, Pix limit (window
    read only), OTP suspension and face enrollment (read only); never a challenge, a cost, a
    Pix count or a suspension; the SIM check is reused from the active decision or recorded as
    `skipped_in_shadow`; audit `shadow` gains `selected_factor`, `divergence` and the rule
    sections; own budget `AAO_SHADOW_TIMEOUT_MS` (50 ms)
  - Shadow divergence kind (ADR-0029): `none`, `stricter`, `more_permissive`, `factor`, `error`;
    lake `decisions` gain `shadow_required_assurance`, `shadow_selected_factor`,
    `shadow_reason_codes`, `shadow_divergence_kind`, `shadow_error`, `shadow_sim_check_status`,
    `shadow_pix_limit_reason`; `/inspect` shows the shadow factor and the kind
  - Shadow report (ADR-0029): `policies shadow-report --lake --review-capacity [--version]
    [--json]`: divergence by use case and kind, added manual reviews (per day, peak, reason),
    factor cost of both policies (shadow `estimated_factor_cost_brl`, lake
    `shadow_estimated_factor_cost_brl`), latency, SIM checks skipped, shadow errors; checks the
    five promotion criteria (14 days, review capacity of 40/day, p95 < 300 ms, nothing more
    permissive, shadow errors under 1%)
  - Shadow rollout runbook `docs/runbooks/shadow-policy-v4.md` and its end-to-end test (Postgres,
    Redis, CLI, HTTP API: seed, v3 active, v4 shadow, mule / SIM swap / no-face traffic, lake
    export, report, promotion); `make shadow-report REVIEW_CAPACITY=<n>`
  - Provider SLA catalog (ADR-0030): versioned TOML per contract (`synthetic-sla-2026-12`,
    SYNTHETIC) with availability, p95/p99, factor success rate and credit tiers per service;
    timeouts from the contracted p99, one per provider (device, bureau, SIM check, face
    enrollment, factors); the decision's sequential stages are checked against
    `AAO_DECISION_TIMEOUT_MS` at startup (`SlaBudgetError`); `AAO_SLA_VERSION`,
    `AAO_DECISION_COMPUTE_RESERVE_MS`, `AAO_FACE_ENROLLMENT_TIMEOUT_MS`; the timeout settings
    become optional overrides
  - Provider calls (ADR-0030, step 2): factor attempts record `provider`, `provider_status` and
    `latency_ms` (migration `0014`); the challenge audit entry carries the consumption context;
    new lake table `provider_calls`, one row per lookup, dispatch or verify (decision, shadow,
    challenge)
  - `providers sla-report` (ADR-0030, step 3): per month, provider and service, availability,
    p95/p99, timeout rate and factor success against the contract in force, breaches and
    estimated service credits (never in the ledger); `--month`, `--sla-version`,
    `--min-calls`, `--fail-on-breach` (exit 2), `--json`; `make sla-report`
  - Simulators calibrated on the SLA catalog (ADR-0030, step 4): per-service latency profiles
    (p95/p99 at 90% of the contract, never reaching the timeout), `AAO_SIM_LATENCY_PROFILE`
    (`fixed` | `sla`), `AAO_SIM_LATENCY_SCALE`; `providers load-check` (decision p95 under
    SYNTHETIC load, degraded decisions, exit 2 over budget), `make load-check`; runbook
    `docs/runbooks/provider-slas.md`; `providers` commands moved to `cli_providers.py`
  - Face bureau (ADR-0031, step 1): `FaceBureauProvider` port (1:1 with the document photo,
    1:N count of other identities, reference only), deterministic `FaceBureauSimulator` with
    demo captures, SYNTHETIC price `synthetic-bureau-2026-12` (R$ 0.90), SLA catalog
    `synthetic-sla-2026-12b` with the bureau (services required from the day they joined),
    `AAO_FACE_BUREAU_TIMEOUT_MS`
  - Face enrollment provenance (ADR-0031, step 2): the lookup returns `FaceEnrollment`
    (`enrolled`, `bureau_checked_at`); audit section, lake `decisions.face_enrolled` and
    `face_bureau_checked_at`, `/inspect`; demo subject `subj-demo-bureau-checked`
  - Attack matrix v2 (ADR-0031, step 3): a bureau-checked face resists credit abuse;
    `backtest --attack-matrix` (default `attack-matrix-v2`) and `--face-bureau-since`
    (counterfactual go-live; accounts opened since then have a checked face)
  - Face instead of review on credit (ADR-0031, step 4a, decision F): `policy-v5` (draft) adds
    `[face_instead_of_review]`; a credit request in the manual-review band asks for face 1:1
    when the enrollment is bureau-checked (degraded signals, floor blocks and no answer keep the
    review); reason code `FACE_INSTEAD_OF_REVIEW`, audit section `face_instead_of_review`;
    backtest rows for swapped reviews; `rules-v3:policy-v5` among the default candidates
  - Bureau selfie for a profile change without a face (ADR-0031, step 4b, decision C):
    `policy-v5` adds `[bureau_selfie]`; factor `face_bureau_match` (HIGH, out of the cost-based
    catalog, billed per verification at R$ 0.90); passes when matched and under no other
    identity, then enrolls the face as bureau-checked (`FaceEnroller` port); failed goes to
    manual review; no bureau or no price keeps the review. Demo capture
    `capture-demo-bureau-ok`; reason codes and glossary entries (also `FACE_INSTEAD_OF_REVIEW`)
  - Face bureau report and runbook (ADR-0031, step 5): shadow divergence kind
    `review_to_face` (a review replaced by face under an approved rule; not `more_permissive`),
    shadow report section and examples, `/inspect` label; backtest report
    `docs/backtests/2026-12-17-face-bureau.md` (sensitivity to the go-live and to decision B);
    runbook `docs/runbooks/shadow-policy-v5.md`
  - Mandatory face at onboarding (ADR-0032): an account opened since `AAO_FACE_ONBOARDING_SINCE`
    (SYNTHETIC 2026-12-17) must have a bureau-checked face; a lookup that contradicts it adds
    `NEW_ACCOUNT_FACE_INCONSISTENT` (no face: manual review, never a bureau selfie; face not
    checked: no face instead of review); audit section `face_onboarding`
  - Face enrollment in the backtest (ADR-0032, D-i): `synthetic-lake-v5` with `face_enrolled`
    (every new account has a face, 5% of older ones none, SYNTHETIC); the backtest applies the
    face enrollment rule and the bureau selfie, with new metrics (reviews for no face, bureau
    selfies, selfies failed); `attack-matrix-v3` (a mule also defeats the bureau selfie) is the
    backtest default; report `docs/backtests/2026-12-17-face-onboarding.md`
  - Legitimate new accounts in the lake (ADR-0033): `synthetic-lake-v6` opens 8% of legitimate
    accounts inside the window (one new phone, one network and place, activity x0.7, events
    only after the opening; SYNTHETIC); `LakeConfig.new_account_rate`
  - Backtest segment by account age (`under_30_days`, `30_days_or_more`, `unknown`) and report
    `docs/backtests/2026-12-17-new-accounts.md`: `ACCOUNT_NEW`, the new-account Pix limit and
    face instead of review measured on legitimate new customers
  - Review deadline for a held Pix (ADR-0034, step 1): 30 min by day (06:00-20:00 Brasília) and
    60 min at night, `AAO_PIX_REVIEW_DEADLINE_DAY_MINUTES` / `_NIGHT_MINUTES`; the decision
    returns and audits `review_deadline`
  - Held Pix status (ADR-0034, step 2): `GET /v1/decisions/{event_id}/review` (owner only)
    answers `pending`, `released`, `denied` or `expired`, derived when read; the first read past
    the deadline appends a `review_expired` audit entry (`PIX_REVIEW_EXPIRED`), once. A verdict
    after the deadline is recorded with `late` (migration 0015, lake column) and does not
    release the Pix. The review queue puts live deadlines first; `review queue` and `/inspect`
    show the deadline
  - Pattern investigator (ADR-0035, Phase 3 step 11): five fixed DuckDB detectors without
    labels (shared device, shared network, Pix burst, young accounts with high Pix volume,
    daily risk-signal spikes) and an agent whose hypotheses must cite the findings (one retry,
    then the run fails); the model gets no example ids; a `pattern_report` proposal changes
    nothing; `patterns scan` and `patterns investigate`
  - Agent evals (ADR-0036, Phase 3 step 12): `python -m orchestrator.evals run`, `make eval`
    (real model, by hand, never in CI, capped at US$ 5 per run) and `make eval-fake`; a seeded
    SYNTHETIC lake with the active rules replayed; explainer faithfulness, case review agreement
    with labels, optimizer proposals and floor, investigator grounding and detector precision;
    fixed gates (0 personal data, 0 labels sent, 0 proposals below the floor); runs in
    `evals/runs/`, the first complete real run becomes `evals/baseline.json`. `Replayed` keeps
    the assessment; `weakened_below_floor` shared by `check_diff` and the evals
  - LLM tracing (ADR-0037, Phase 3 step 13a): `LlmTracer` port called by the gateway after
    metering, masked text only (answers masked again), best effort under
    `AAO_LANGFUSE_TIMEOUT_S`; Langfuse adapter over its public HTTP API (one trace per agent
    run, one generation per call); compose profile `tracing` with a self-hosted Langfuse;
    `tracing purge` / `make trace-purge` keep 30 days (`AAO_TRACE_RETENTION_DAYS`); off unless
    `AAO_LANGFUSE_HOST` and both keys are set; `httpx` is now a runtime dependency
  - Agent views in `/inspect` (Phase 3 step 13b): recent agent runs (status, trigger, LLM
    calls, tokens, cost, error) with their steps and proposals, and LLM spend by agent and cost
    center; `/inspect/api/agents/runs`, `/inspect/api/agents/runs/{run_id}`,
    `/inspect/api/agents/costs`. The in-memory runtime shares one agent store between the
    explainer and the page
  - Review queue sizing (ADR-0034, step 3): `review-load` replays the lake and reports held Pix
    by Brasília hour, analysts by Erlang C and a replay of the real arrivals through 1, 2, ...
    analysts on duty (expired held Pix, legitimate ones among them); `Backtester.observer`;
    report `docs/backtests/2026-12-17-review-queue.md`
- Phase 2: factors, policy and FinOps:
  - Step-up challenges (ADR-0008): immutable challenge plus append-only attempts; OTP
    (WhatsApp/SMS), biometrics and transactional password ports with simulators; 3 attempts,
    5-minute TTL, 3 sends; fallback to the next cheapest factor; fail-safe deny (manual review for
    credit); billing of effective results only. `GET /v1/challenges/{id}`, `POST …/dispatch`,
    `POST …/attempts`
  - Versioned price catalog and consumer registry in Postgres, loaded from reviewed files with a
    CLI and `approved_by`, served from refreshed snapshots (ADR-0009); stricter-only consumer
    policy overrides
  - Per-consumer API keys; the credential decides the consumer; hash-only storage; revocation;
    public SYNTHETIC demo keys for local use (ADR-0010)
  - Policy lifecycle draft → shadow → active with rollback; shadow results in the audit trail only
    (ADR-0011)
  - Monthly budgets per cost center with alerts at 80% and 100%, `over_budget` cost events;
    decisions unchanged (ADR-0012)
  - `GET /v1/showback` (JSON and CSV), scoped to the caller's cost center (ADR-0012)
  - `/inspect` Phase 2: challenges with one-click answers, budget meters, spend by category,
    decisions by outcome, shadow column
  - Migrations 0002–0009; CLI groups `prices`, `consumers`, `apikeys`, `policies`
### Changed
- CI, `Dockerfile` and `docker-compose.yml` pull the official Python, Postgres and Redis
  images from the AWS public mirror (`public.ecr.aws/docker/library/...`): Docker Hub was
  rejecting GitHub's shared runner IPs (429, failed sign-ins by others)
- `consumer_id` in request bodies is optional; when sent it must match the API key (403
  `CONSUMER_MISMATCH`). Requests without a valid key get 401.
- FR-10 no longer degrades the factor at 100% of the budget (product decision C).
### Fixed (Phase 2 code review)
- Challenges reject an unknown or inactive consumer (403).
- One dispatch/verification per challenge at a time (409 `CHALLENGE_BUSY`): concurrent requests
  no longer bill the provider twice while recording one cost event.
- Budget check reads an append-only month-to-date total (`budget_spend`) instead of summing the
  month under the global lock.
- `prices load` refuses a backdated price for an item that already has one.
- Deciding an event again with step-up opens a new challenge instead of failing with 500;
  `DuplicateEntryError` maps to 409 `DUPLICATE_ENTRY`.
- Local inspection page at `/inspect` (ADR-0007): recent decisions, showback per cost center,
  audit-chain verification and 12 one-click demo scenarios. Disabled unless `AAO_INSPECT_ENABLED=true`.
- Phase 1 decision core:
  - Domain model (Decimal BRL money, consumption context, signals, decision, cost event)
  - Consumer registry and context validation
  - Device/bureau ports with deterministic simulators, and a synthetic price catalog
  - Parallel enrichment with timeouts and cost attribution (only effective results are billed)
  - Rule-based risk scorer (`rules-v1`) and versioned policy engine (`policy-v1`) with
    non-overridable security floors (including a hard block on rejected KYC) and a fail-safe matrix
  - Cost-aware factor selection
  - Hash-chained append-only audit log and cost ledger; idempotency keys per consumer
  - `POST /v1/decisions`, with estimated factor and total cost on each decision
  - Postgres journal (append-only triggers) and Redis idempotency; integration CI job
  - ADR-0005 and ADR-0006
- Phase 0 foundation: repo structure, FastAPI skeleton with `/health`, Docker Compose
  (API, Postgres, Redis), CI (lint, types, tests, gitleaks), pre-commit, PRD, metrics, roadmap,
  data model and ADRs 0001–0004.

[Unreleased]: https://github.com/fav2308/adaptive-auth-orchestrator/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/fav2308/adaptive-auth-orchestrator/releases/tag/v0.1.0
