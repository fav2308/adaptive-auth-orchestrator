# Open questions for the PM

**Status:** Partly resolved by ADR-0052 (Accepted 2026-12-22); the rest wait for PM decisions · **Owner:** mobile-designer · **Date:** 2026-12-22

Each question has a **proposed default**: the specs are drawn with it, so the PM can approve
by default and only argue the ones that matter. ADR-0052 was accepted with all its defaults:
rows marked **Resolved** quote the answer and its ADR section or question number (qN). Questions marked **[rule]**
are business rules the designer must not decide.

## A. Alignment with the signal contract and the API

| ID | Question | Proposed default |
|---|---|---|
| Q-A1 | How does the app learn *why* a check appears without seeing reason codes? | **Open, to be specified in 5.3 (bank backend).** Proposal kept: the bank backend maps reason codes to a `why_category` (`new_device`, `new_place`, `high_value`, `recent_change`, `new_account`, `protection_mode`) and sends only that; the app never receives reason codes (README table). |
| Q-A2 | Which registered consumer does each app event use? | **Resolved (ADR-0052 §6, q13):** everything the app does is consumer `bank-app`, cost center `CC-5500`, BU `digital-bank`, `demo = true`, use cases login, pix, credit_request, profile_change. |
| Q-A3 | Wi-Fi id needs location on Android 10+; iOS needs an entitlement Expo Go lacks. | **Resolved (ADR-0052 §2 and Consequences):** `network.wifi_hash` = 16 hex of HMAC-SHA256(per-install salt, SSID), only on Wi-Fi; usually `null` on iPhone. No carrier fallback. Salt per install (q10). |
| Q-A4 | OTP autofill: iOS one-time-code works with SMS; Android SMS Retriever needs an app hash. In the simulation there is no real SMS. | Show the simulated code in a demo-styled notification banner (as ONB-04), never as a bank screen. Autofill wired for the day a real provider is plugged. |
| Q-A5 | Is the phone's own biometric (unlocking the stored password) the same as the factor `face_biometrics`? | Open. Default: no. Native biometrics is a local convenience that unlocks the password; `face_biometrics` is always the provider's face check (CHL-03). |
| Q-A6 | Field names and units for the derived signals. | **Resolved (ADR-0052 §2):** `app-signals-v1` names used verbatim in the specs (`typing.*` on `password`/`pix_amount` only, `touch.*`, `geo.geohash` 5 chars, `geo.permission`, `network.kind`/`wifi_hash`, `device.*`, `source`/`scenario`, `collected_at`). Motion and session-timing signals from the first draft were dropped. |
| Q-A7 | Transaction facts sent with a Pix: first payment to this recipient, recipient account age? | Open (not in ADR-0052). Default: the bank backend sends amount and key only for now; `recipient_first_time` proposed for 5.3. |
| Q-A8 | Should the app detect an active phone call during a Pix (a known coached-scam signal; iOS CallKit observer, Android needs a permission)? | Not in this phase. Listed for a later step because it is sensitive and needs its own LGPD wording. |

| Q-A9 | Is the "new install" login one decision (binding as `profile_change`) or a `login` followed by a `profile_change`? | Open, for 5.3. Default: one `profile_change` after the bank checks the password (LOG-11/12), so the customer sees one face check, not two. |

## B. Brand

| ID | Question | Proposed default |
|---|---|---|
| Q-B1 | "Buckyou" read aloud in English can sound like an insult. | **Resolved (PM, 2026-12-22):** the bank is renamed **Orla** ([naming.md](naming.md)). Trademark, INPI and domain search before public use is the PM's responsibility. |
| Q-B2 | May we use the official Pix symbol in a simulated app? | No by default: use our own "arrows exchange" glyph and the word "Pix". Use the official symbol only if its usage guide clearly allows it. |
| Q-B3 | Brand line "Seguro sem drama." for splash and store-like screens? | Yes, as a draft for the copywriter. |
| Q-B4 | pt-BR article: "a Orla" (feminine, as the word) in copy? | Yes: "a Orla nunca pede códigos por telefone". |

## O. Onboarding

| ID | Question | Proposed default |
|---|---|---|
| Q-O1 | Should account opening go through the orchestrator? | **Resolved (ADR-0052 §1, q18):** opening the account and binding its first install is one `profile_change` decision with face. No `onboarding` use case for now. |
| Q-O2 | Is binding a new phone a `profile_change`? | **Resolved (ADR-0052 q2):** yes, floor substantial, face per ADR-0027. Password reset is also designed as `profile_change` (still to confirm in 5.3). |
| Q-O3 | A persona that already has an account is chosen on onboarding. | Card shows "Já tem conta"; choosing it goes to LOG-10 (login on a new device). One account per persona. |
| Q-O4 | One 4-digit app password for unlock and as the `transactional_password` factor? | Open. Default: one 4-digit password. Must match the format of the 5 seeded customers' passwords (ADR-0052 §1) in 5.3. |
| Q-O5 **[rule]** | Onboarding selfie fails or matches other CPFs: how long is the review, and what can the restricted account do? | Restricted account: Home and Security work; Pix and credit disabled with the reason. In the demo, an analyst releases it from the CLI/dashboard; no deadline shown, "avisamos por aqui". |
| Q-O6 | A phone without secure hardware, or an emulator. | **Resolved (ADR-0052 §1, q9):** Expo Go has no hardware-backed key; the secret lives in `expo-secure-store`. App-reported emulator/root is scored and blocks habitual context, never a hard block. |
| Q-O7 | Typing/touch signals: on by default or opt-in? | **Resolved (ADR-0052 §7, q12):** legal basis LGPD art. 11, II, g; one in-app screen explains each signal before use; each can be turned off and is then sent as `null`, with no risk points. Designed as on by default with the switch at ONB-12 and SEC-40. |

## L. Login and devices

| ID | Question | Proposed default |
|---|---|---|
| Q-L1 | When does an unlock create a `login` event? | **Resolved (ADR-0052 §1, q4):** sessions have a 10-minute idle timeout; a cold start without a valid session or a return after the timeout goes through LOG-01 and a `login` event. |
| Q-L2 | How many trusted phones? | **Resolved (ADR-0052 q3):** up to 2 bound installs per customer. A third asks which to replace (LOG-13). |
| Q-L3 | New phone, customer declines binding. | **Resolved (ADR-0052 §1):** not possible: a session is bound to one customer and one install, and the bank binds only after allow or a passed challenge. The "Agora não" option and the limited session were removed. |

## P. Pix

| ID | Question | Proposed default |
|---|---|---|
| Q-P1 **[rule]** | Do we tell new accounts the R$ 3.000 / 24 h review rule up front (ONB-14, PIX-10, SEC-20)? Do we pre-announce the extra check for high-value Pix (≥ R$ 1.000)? | Tell the new-account rule (no surprise hold; it is a protection the customer can plan around). Do **not** pre-announce the high-value check (it is not always triggered and would read as a threshold to game). |
| Q-P2 **[rule]** | During a held Pix, is the amount reserved from the available balance? | Yes: "reservado do seu saldo", released at once if the Pix is not sent. Prevents double spending and is honest about where the money is. |
| Q-P3 **[rule] [ADR-0052]** | The brief asks for a "both OTP and face" step-up. The orchestrator opens one factor per challenge. | Not in this phase. The shell supports a "1 de 2" stepper (CHL-06) if the PM wants a two-factor rule; it needs a policy change and an ADR. |
| Q-P4 **[rule]** | Can the customer cancel a held Pix while it is pending? | Yes (it is the safe direction). The case is closed as cancelled by the customer; the analyst sees it. Needs a backend endpoint. |
| Q-P5 | Contacts: read the phone's address book? | No. Only Orla's synthetic contacts and recents. Avoids a sensitive permission and real people's data. |
| Q-P6 | What does a denied Pix say during an outage? | Partly **resolved (ADR-0052 q1):** if the bank cannot reach the orchestrator the Pix is denied, never queued (PIX-24 B). Open: the copy keeps "Tente de novo em alguns minutos" and does not suggest a smaller amount. |
| Q-P7 **[rule]** | Night Pix limit (20h to 6h) shown in SEC-20. | Show day and night limits with SYNTHETIC defaults (night lower). Values to be set by the PM. |

## H. Challenges

| ID | Question | Proposed default |
|---|---|---|
| Q-H1 | OTP resend cooldown. | 30 s between sends, max 3 sends (ADR-0008 `max_dispatches`). |
| Q-H2 | Show attempts left before the first wrong answer? | No: only after a wrong attempt ("Você tem mais 2 tentativas"). Less anxiety. |

## C. Credit

| ID | Question | Proposed default |
|---|---|---|
| Q-C1 **[rule]** | Service level for a credit review (no deadline in ADR-0034). | Show "Em geral respondemos em até 1 dia útil." Nothing is charged until approval. |
| Q-C2 **[rule]** | Underwriting is outside the orchestrator: is every offer pre-approved? | Yes, up to a SYNTHETIC limit per persona (e.g. R$ 5.000 to R$ 30.000). The orchestrator only decides the authentication. |
| Q-C3 | SYNTHETIC rates, IOF and CET values. | Fixed table per persona, clearly synthetic; CET always shown. |
| Q-C5 | The credit amount is not a `typing.field` in `app-signals-v1`. | Open. Default: no typing signal on credit for now; propose `credit_amount` for a future version. |
| Q-C4 | Keep the optional "purpose" step (CRD-04)? | Keep (skippable); it helps the analyst read a review case. |

## S. Security center

| ID | Question | Proposed default |
|---|---|---|
| Q-S1 **[rule]** | Which security-center actions are `profile_change` (face)? | Un-trusting this phone, raising a Pix limit, changing the password, re-enabling codes. Lowering a limit has no step-up. Raised limits take effect after 24 h. |
| Q-S2 | Recent logins need a customer-safe read of past login decisions. | Open, for 5.3. A read endpoint in the bank backend: outcome, factor family, region (Q-S5), device label, time. Never reason codes or scores. |
| Q-S3 **[rule]** | Show "recent SIM change" on the Protected card? | No by default: the SIM check is the bank's, and showing it could alarm without reason. Show only "new trusted phone" in the last 7 days. |
| Q-S4 **[rule]** | "Bloquear acesso agora": what is blocked and how is it lifted? | Signs out every phone and pauses outgoing Pix; lifted by a face check on a trusted phone, or by support. Needs a backend rule and an ADR. |
| Q-S5 | Recent logins show a region name, but the phone never sends a city. | Open, for 5.3. Default: the bank backend maps the 0.1° cell to a coarse region name with an offline table (no external geocoding); else "Região não disponível". |

## D. Demo panel

| ID | Question | Proposed default |
|---|---|---|
| Q-D1 | How is the panel enabled? | Build flag `EXPO_PUBLIC_DEMO_PANEL=1`, on in the demo build, off otherwise. Long-press 2 s on the mark, 7 taps on the version, and an accessibility action. |
| Q-D2 | How does the app steer SIM swap and other server-side simulators? | **Resolved (ADR-0052 §3, q16):** the event carries `source=scenario` + id; the bank backend forwards it; simulators apply directives only with `AAO_DEMO_SCENARIOS=true`, outside production, for `bank-app`; a directive only makes a signal riskier. |
| Q-D3 | Should events carry the active demo scenario? | **Resolved (ADR-0052 §3):** yes, `source`/`scenario`; audit `app_signals` section, lake `app_scenario`, dashboard DEMO badge; excluded from all learning. |
| Q-D4 | Does the score use typing yet? | **Resolved (ADR-0052 §4, q17):** app-signal rules are in the shadow scorer `rules-v4`; the active decision uses existing signals only. The panel marks those effects "efeito no shadow". |

| Q-D5 | Typing profiles, forced face outcome, emulator/root and provider-outage overrides are not ADR-0052 scenarios. | Open, out of the build. Default: propose them for a future `app-signals` version if the PM wants them in demos. |

## X. Future use cases seen in the showcase

| ID | Question | Proposed default |
|---|---|---|
| Q-X1 | Card data reveal, boleto payment, personal-data edit are orchestrator use cases in a real bank. | Out of scope now; note for a later phase (`card_data_view`, `bill_payment`, `profile_change`). |
