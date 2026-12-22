# Open questions for the PM

**Status:** Waiting for PM decisions · **Owner:** mobile-designer · **Date:** 2026-12-22

Each question has a **proposed default**: the specs are drawn with it, so the PM can approve
by default and only argue the ones that matter. Questions marked **[ADR-0052]** must be aligned
with the backend engineer's signal contract (written in parallel). Questions marked **[rule]**
are business rules the designer must not decide.

## A. Alignment with the signal contract and the API

| ID | Question | Proposed default |
|---|---|---|
| Q-A1 **[ADR-0052]** | How does the app learn *why* a check appears without seeing reason codes? | The API returns a customer-safe `why_category` (one of `new_device`, `new_place`, `high_value`, `recent_change`, `new_account`, `protection_mode`), mapped from reason codes on the server (README table). Reason codes stay out of the app except the demo panel log. |
| Q-A2 **[ADR-0052]** | Which registered consumer does each app event use? Today `pix-app` (login, pix), `cards-app` (login, credit_request), `registry-app` (profile_change). | Register one consumer per journey of the app, all with cost center of Buckyou's simulated BUs: reuse `pix-app` for login and Pix, `cards-app` for credit, `registry-app` for device binding and password reset. No new consumer, so showback keeps working. |
| Q-A3 **[ADR-0052]** | Wi-Fi id needs location permission on Android 10+ and iOS (plus an entitlement on iOS, not available in Expo Go). | Without permission or entitlement, `network.hash` = salted hash of the network type + carrier name (coarser), flagged as `network_source = "carrier"`. Disclosed on SEC-40. |
| Q-A4 | OTP autofill: iOS one-time-code works with SMS; Android SMS Retriever needs an app hash. In the simulation there is no real SMS. | Show the simulated code in a demo-styled notification banner (as ONB-04), never as a bank screen. Autofill wired for the day a real provider is plugged. |
| Q-A5 **[ADR-0052]** | Is the phone's own biometric (Face ID / fingerprint unlocking the stored password) the same as the factor `face_biometrics`? | No. Native biometrics is a local convenience that unlocks `transactional_password` (assurance LOW). `face_biometrics` (HIGH) is always the provider's 1:1 face check (CHL-03). The event says which was used. |
| Q-A6 **[ADR-0052]** | Field names and units for the derived signals (README "Signals vocabulary"). | Generic names in this spec: `device.binding`, `device.flags`, `location.coarse` (0.1° per ADR-0023), `network.hash`, `behavior.typing`, `behavior.touch`, `behavior.motion`, `session.flow`. Rename to ADR-0052's names when it lands; the specs only need the meaning. |
| Q-A7 **[ADR-0052]** | Transaction facts sent with a Pix: first payment to this recipient, recipient account age bucket? | Send `recipient_first_time` (bool) and the key type. Recipient account age only if the simulated DICT provides it. |
| Q-A8 | Should the app detect an active phone call during a Pix (a known coached-scam signal; iOS CallKit observer, Android needs a permission)? | Not in this phase. Listed for a later step because it is sensitive and needs its own LGPD wording. |

## B. Brand

| ID | Question | Proposed default |
|---|---|---|
| Q-B1 | "Buckyou" read aloud in English can sound like an insult. Intended? | Keep the name (PM's choice) and always write it lowercase in the wordmark ("buckyou"); en-US copy avoids puns on it. Confirm. |
| Q-B2 | May we use the official Pix symbol in a simulated app? | No by default: use our own "arrows exchange" glyph and the word "Pix". Use the official symbol only if its usage guide clearly allows it. |
| Q-B3 | Brand line "Seguro sem drama." for splash and store-like screens? | Yes, as a draft for the copywriter. |

## O. Onboarding

| ID | Question | Proposed default |
|---|---|---|
| Q-O1 **[rule]** | Onboarding is outside the orchestrator (ADR-0031 A-i). Should account opening become a use case (`account_opening`) now? | Not in this step. Onboarding enrols the bureau-checked face and binds the phone; the first decision is the `login` at ONB-14. Revisit when the PM wants onboarding fraud (mule accounts) in the orchestrator. |
| Q-O2 **[rule]** | Is binding a new phone (and resetting the password) a `profile_change`? | Yes. Policy-v4 then asks face 1:1 every time (ADR-0027), which is the right friction for a takeover path. |
| Q-O3 | A persona that already has an account is chosen on onboarding. | Card shows "Já tem conta"; choosing it goes to LOG-10 (login on a new device). One account per persona. |
| Q-O4 **[rule]** | One 4-digit app password for unlock and as the `transactional_password` factor, or two passwords? | One 4-digit password (simpler, as leading Brazilian digital banks do). New phones always need more than the password anyway. |
| Q-O5 **[rule]** | Onboarding selfie fails or matches other CPFs: how long is the review, and what can the restricted account do? | Restricted account: Home and Security work; Pix and credit disabled with the reason. In the demo, an analyst releases it from the CLI/dashboard; no deadline shown, "avisamos por aqui". |
| Q-O6 **[rule]** | A phone without secure hardware (or an emulator) cannot create a binding key. | Allow a limited account (every Pix and credit asks for more confirmation per policy); the flag goes in `device.flags`. Do not block onboarding. |
| Q-O7 **[rule]** | Typing/touch/motion signals: on by default (fraud-prevention purpose) with an opt-out, or opt-in? | On by default, disclosed at ONB-12 with a live demo, switch in ONB-12 and SEC-40. Turning it off may mean more confirmations. Legal to confirm the LGPD basis. |

## L. Login and devices

| ID | Question | Proposed default |
|---|---|---|
| Q-L1 **[rule]** | When does an unlock create a `login` event? | Cold start, and return after 5 min in the background. Shorter app switches do not re-authenticate. |
| Q-L2 **[rule]** | How many trusted phones? | One at a time. Binding a new phone un-trusts the previous one and notifies it. Clear story against takeover and SIM swap. |
| Q-L3 **[rule]** | Customer logs in on a new phone and says "Agora não" to binding. | Limited session: can see everything; every money action asks for confirmation per policy (the event carries "not bound"); a banner offers binding. |

## P. Pix

| ID | Question | Proposed default |
|---|---|---|
| Q-P1 **[rule]** | Do we tell new accounts the R$ 3.000 / 24 h review rule up front (ONB-14, PIX-10, SEC-20)? Do we pre-announce the extra check for high-value Pix (≥ R$ 1.000)? | Tell the new-account rule (no surprise hold; it is a protection the customer can plan around). Do **not** pre-announce the high-value check (it is not always triggered and would read as a threshold to game). |
| Q-P2 **[rule]** | During a held Pix, is the amount reserved from the available balance? | Yes: "reservado do seu saldo", released at once if the Pix is not sent. Prevents double spending and is honest about where the money is. |
| Q-P3 **[rule] [ADR-0052]** | The brief asks for a "both OTP and face" step-up. The orchestrator opens one factor per challenge. | Not in this phase. The shell supports a "1 de 2" stepper (CHL-06) if the PM wants a two-factor rule; it needs a policy change and an ADR. |
| Q-P4 **[rule]** | Can the customer cancel a held Pix while it is pending? | Yes (it is the safe direction). The case is closed as cancelled by the customer; the analyst sees it. Needs a backend endpoint. |
| Q-P5 | Contacts: read the phone's address book? | No. Only Buckyou's synthetic contacts and recents. Avoids a sensitive permission and real people's data. |
| Q-P6 **[rule]** | What does a denied Pix say about next steps for a high-value Pix during an outage? | "Tente de novo em alguns minutos". We do not suggest sending a smaller amount (it would teach the threshold). |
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
| Q-C4 | Keep the optional "purpose" step (CRD-04)? | Keep (skippable); it helps the analyst read a review case. |

## S. Security center

| ID | Question | Proposed default |
|---|---|---|
| Q-S1 **[rule]** | Which security-center actions are `profile_change` (face)? | Un-trusting this phone, raising a Pix limit, changing the password, re-enabling codes. Lowering a limit has no step-up. Raised limits take effect after 24 h. |
| Q-S2 **[ADR-0052]** | Recent logins need a customer-safe read of past login decisions. | A new read endpoint for the app's BFF: outcome, factor family, city, device label, time. Never reason codes or scores. |
| Q-S3 **[rule]** | Show "recent SIM change" on the Protected card? | No by default: the SIM check is the bank's, and showing it could alarm without reason. Show only "new trusted phone" in the last 7 days. |
| Q-S4 **[rule]** | "Bloquear acesso agora": what is blocked and how is it lifted? | Signs out every phone and pauses outgoing Pix; lifted by a face check on a trusted phone, or by support. Needs a backend rule and an ADR. |

## D. Demo panel

| ID | Question | Proposed default |
|---|---|---|
| Q-D1 | How is the panel enabled? | Build flag `EXPO_PUBLIC_DEMO_PANEL=1`, on in the demo build, off otherwise. Long-press 2 s on the mark, 7 taps on the version, and an accessibility action. |
| Q-D2 **[ADR-0052]** | SIM swap, face outcome and provider outages live in server simulators. How does the app ask for them? | A demo-only endpoint on the simulated BFF that sets per-subject simulator overrides, available only in the local/demo environment, never in a "real" deployment, and recorded in the audit trail as demo. |
| Q-D3 **[ADR-0052]** | Should events carry the active demo scenario? | Yes, as a `demo_scenario` label for the dashboard and the lake; never read by the score or the policy. |
| Q-D4 **[ADR-0052]** | Does the score use `behavior.typing` yet? If not, the "Digitação" scenario changes nothing visible. | Keep the scenario; until a rule uses it, the event log shows the signal was sent and the panel says "sinal enviado, sem regra ativa". |

## X. Future use cases seen in the showcase

| ID | Question | Proposed default |
|---|---|---|
| Q-X1 | Card data reveal, boleto payment, personal-data edit are orchestrator use cases in a real bank. | Out of scope now; note for a later phase (`card_data_view`, `bill_payment`, `profile_change`). |
