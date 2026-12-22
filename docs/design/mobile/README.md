# Buckyou app: experience design (Phase 5, step 5.4)

**Status:** Draft for PM review · **Owner:** mobile-designer · **Date:** 2026-12-22
**Platform:** React Native + Expo (iOS and Android, Expo Go), pt-BR first, light and dark.
**Aligned with:** [ADR-0052](../../architecture/adr/0052-simulated-bank-app-and-device-signals.md)
(simulated bank app, bank backend, signal contract `app-signals-v1`), Accepted 2026-12-22.

Buckyou is a **fictitious** digital bank whose app feeds the adaptive authentication
orchestrator with real events: login, Pix, credit request and profile change (account opening
and device binding). The app talks only to the **bank backend** (`bank/`, ADR-0052 §1), which
calls the orchestrator as the registered consumer **`bank-app`** (cost center `CC-5500`, BU
`digital-bank`). The app never holds an orchestrator key and never receives reason codes.
The products that matter for the orchestrator work end to end; the rest of the bank is a
polished showcase that says "em breve". Everything shown is SYNTHETIC.

## Index

| File | What it covers | Kind |
|---|---|---|
| [brand.md](brand.md) + [brand/buckyou-mark.svg](brand/buckyou-mark.svg) | Personality, logo, colour, type, icons, illustration, motion | Foundation |
| [tokens.ts](tokens.ts) | Colour (light/dark, contrast table), type, space, radius, elevation, motion, haptics | Foundation |
| [components.md](components.md) | Component library and shared states | Foundation |
| [onboarding.md](onboarding.md) | Account opening: consent, data, selfie, device binding, password, permissions | **Working** |
| [login.md](login.md) | Unlock on a bound device, login on a new device, forgot password | **Working** |
| [home.md](home.md) | Balance, quick actions, activity, the "protegido" card | **Working** |
| [pix.md](pix.md) | Pix send: key or contact, amount, review, confirm, every outcome | **Working** |
| [credit.md](credit.md) | Personal-loan simulation and request | **Working** |
| [challenges.md](challenges.md) | Shared step-up, denied, held and degraded screens (password, OTP, face, selfie, device binding) | **Working** |
| [security-center.md](security-center.md) | Trusted devices, recent logins, Pix limits, report fraud, signals explained | **Working** |
| [demo-panel.md](demo-panel.md) | Hidden scenario panel (travel, Wi-Fi, SIM swap, burst, new device, typing) | **Working** (demo tool) |
| [showcase.md](showcase.md) | Cards, investments, insurance, payments, profile/settings, inbox | Showcase |
| [open-questions.md](open-questions.md) | Decisions for the PM, each with a proposed default | Decisions |
| [naming.md](naming.md) | Alternatives to the name "Buckyou" (Q-B1), ranked | Decision |

`challenges.md` is an addition to the brief: OTP, face and the deny/held screens are the same
in login, Pix and credit, so they are specified once and referenced.

## Experience principles

1. **Zero friction is the default.** When the orchestrator allows, the customer sees no
   security step at all. Every extra tap must come from a decision, never from the UI.
2. **Friction is explained in one sentence, in plain pt-BR.** Each check says *why* ("é a
   primeira vez deste celular na sua conta"), *what* to do and *what happens next*. Never a
   reason code, never "risk", never an accusation.
3. **Every stop has a safe next step.** A deny or a hold always says whether the money left
   the account (it did not), what the customer can do now, and how to reach help.
4. **Honest sensors.** The app says what it reads from the phone, why, and that only derived
   signals leave it: cadence statistics, a ~5 km geohash cell, a hashed Wi-Fi id, device flags.
   Never raw coordinates, network names or keystrokes. Every permission is optional, asked in
   context, and the app keeps working without it.
5. **Calm security.** Step-ups use the action colour (cobalt), not alarm colours. Red is for a
   real stop. No shake, no siren, no countdown in red unless the deadline really passed.
6. **Speed is a feature.** Skeletons in under 100 ms, the decision answered inside the
   orchestrator's 300 ms p95; anything over 1 s gets an honest label.
7. **One product with the operator dashboard.** Same semantic colour names and meanings
   (ADR-0042), same fonts (Inter, JetBrains Mono), same "SYNTHETIC/SIMULADO" amber marker. What
   the customer sees on a step-up is what the analyst sees in the decision trace, in another
   voice.
8. **Platform-native where it matters.** iOS swipe-back and Android system back, native
   biometric prompts (Face ID / Touch ID, BiometricPrompt), system permission dialogs after our
   own explainer, platform haptics, Dynamic Type and Android font scale.
9. **Accessible by construction.** WCAG 2.2 AA contrast (ratios in `tokens.ts`), 48 pt
   targets, text scales to 240% with reflow, every control labelled for VoiceOver and
   TalkBack, reduced motion honoured, no meaning by colour alone, no time limit without an
   option to extend or retry (WCAG 2.2.1).
10. **Synthetic, visibly.** A small "SIMULADO" marker on the splash, the home header, every
    receipt and the "Você" tab; the demo panel looks like a developer tool, never like the bank.

## Navigation map

```mermaid
flowchart TD
  Splash([Splash + SIMULADO]) --> HasAccount{Account on this phone?}
  HasAccount -- no --> Welcome[ONB-01 Welcome]
  Welcome --> Onboarding[[Onboarding stack ONB-02..ONB-14]]
  Welcome -- "Já tenho conta" --> NewDevice[[LOG-10 Login on a new device]]
  Onboarding --> Home
  HasAccount -- "yes, bound" --> Unlock[LOG-01 Unlock: biometrics or password]
  Unlock -- "login event" --> Decision{Orchestrator via bank backend}
  NewDevice -- "password OK, profile_change: bind install" --> Decision
  Decision -- allow --> Home
  Decision -- step_up --> Challenge[[challenges.md]]
  Challenge -- passed --> Home
  Decision -- deny --> Denied[CHL-20 Access denied]
  Decision -- "unreachable (503)" --> Down[LOG-05 Can't confirm now]

  subgraph Tabs [Tab bar]
    Home[Início HOME-01]
    PixTab[Pix PIX-01]
    SecTab[Segurança SEC-01]
    You[Você: profile hub]
  end

  Home --> PixTab
  Home --> Credit[[Credit CRD-01..]]
  Home --> SecTab
  Home --> Showcase[[Showcase: cards, investments, insurance, boletos, inbox]]
  You --> Showcase
  You --> SecTab
  PixTab --> PixFlow[[Pix flow PIX-02..PIX-30]]
  Home -. "long-press on logo, 2 s" .-> Demo[[DEMO-01 Scenario panel]]
  You -. "Sobre > tap version 7x" .-> Demo
```

**Tab bar (4 tabs):** Início · Pix · Segurança · Você. Security is a top-level tab on purpose:
it is a product feature, not a settings page. Cards, investments, insurance and boletos are
reached from Home ("Produtos" row) and "Você". Credit is reached from Home quick actions and the
"Produtos" row.

**Back behaviour:** iOS: swipe-back and the top-left back chevron. Android: system back /
predictive back gesture. Exceptions, on both: no back from a running challenge into the form
(back asks "Cancelar esta confirmação?" in a dialog), no back from a receipt or a final state
(the close button goes Home).

## Working vs showcase

| Flow | Status | Orchestrator use case | Notes |
|---|---|---|---|
| Onboarding | Working | `profile_change`: opening the account and binding its first install is one decision, with face (ADR-0052 §1, q18) | Selfie goes to the face simulator; result and reference only |
| Login, unlock, new device | Working | `login`; binding a new install as `profile_change` (ADR-0052 q2) | Up to 2 bound installs (q3); 10 min idle timeout (q4); orchestrator unreachable → refuse (q1) |
| Home | Working | none (reads) | Shows the protection state |
| Pix send | Working | `pix` | Allow, step-up, deny, held with deadline (ADR-0034), new-account limit (ADR-0028); orchestrator unreachable → denied (q1) |
| Credit request | Working | `credit_request` | Review without deadline |
| Security center | Working | `profile_change` for removing a device or changing limits (Q-S1) | |
| Demo scenario panel | Working (demo) | marks the next events `source=scenario` with a scenario id (ADR-0052 §3) | Persistent DEMO banner on every screen while on |
| Cards, investments, insurance, boletos, profile and settings, inbox | Showcase | none | "Em breve" state, see showcase.md |

## Orchestrator outcome to screen

| Decision (FR-4) | Factor / detail | Customer sees | Spec |
|---|---|---|---|
| `allow` | `passive` | Nothing extra: the action completes | flow files |
| `step_up` | `transactional_password` | Password sheet (4 digits) | challenges.md CHL-01 |
| `step_up` | `otp_sms` / `otp_whatsapp` | Code screen, channel named | CHL-02 |
| `step_up` | `face_biometrics` | Face check | CHL-03 |
| `step_up` | `face_bureau` (no face enrolled) | Selfie with document check wording | CHL-04 |
| `step_up` | factor fallback (send failed, SIM changed, OTP suspended) | The challenge switches factor with one line why | CHL-05 |
| `deny` | any | Calm stop, "seu dinheiro não saiu", next steps | CHL-20 / PIX-24 |
| `manual_review` | Pix (deadline, ADR-0034) | "Pix em análise" with the time it ends | PIX-25 |
| `manual_review` | credit (no deadline) | "Pedido em análise" | CRD-08 |
| challenge exhausted / expired | fail-safe outcome (ADR-0008) | deny (Pix, login) or review (credit) | CHL-21 |

**Customer-facing "why" categories.** Reason codes never reach the app. The **bank backend**
maps them to six plain categories and sends only the category; the app shows one sentence per
category (copy keys `common.why.*`). This is the designer's proposal, **to be specified in 5.3
(bank backend)** (Q-A1):

| Category key | Draft pt-BR | Typical reason codes |
|---|---|---|
| `common.why.new_device` | "É a primeira vez deste celular na sua conta." | `DEVICE_NEW`, `DEVICE_NO_HISTORY` |
| `common.why.new_place` | "Você está num lugar ou rede diferente do habitual." | `LOCATION_MISMATCH`, new network |
| `common.why.high_value` | "Pix de valor mais alto pedem uma confirmação extra." | `HIGH_VALUE`, `HIGH_VALUE_TRANSACTION` |
| `common.why.recent_change` | "Houve uma mudança recente na sua linha ou no seu cadastro." | `SIM_CHANGED_RECENTLY`, `OTP_SUSPENDED_FACE_REQUIRED` |
| `common.why.new_account` | "Contas novas têm um limite de Pix nos primeiros 30 dias." | `ACCOUNT_NEW`, `NEW_ACCOUNT_PIX_LIMIT` |
| `common.why.protection_mode` | "Estamos com uma checagem a mais por precaução." | `DEGRADED_SIGNALS`, any `*_UNAVAILABLE`, others |

We deliberately do **not** name strong fraud signals (emulator, root, bureau flags) to the
customer: it would teach an attacker and accuse a legitimate person. Those fall into
`protection_mode`.

## Signals: `app_signals` (`app-signals-v1`, ADR-0052 §2)

The app sends one optional object, `app_signals`, to the bank backend, which forwards it
unchanged to the orchestrator and never logs or stores it. Field names below are the ADR's,
exactly. Any other field (`lat`, `ssid`, `keys`, ...) is refused with `422`. A signal the
customer turned off, or a denied permission, is sent as `null` (unknown, never a failure, and
no risk points: ADR-0052 q12).

| Field | What leaves the phone | Read on the phone | Permission / control |
|---|---|---|---|
| `schema_version` | `"app-signals-v1"` | constant | none |
| `source`, `scenario` | `device`, or `scenario` + its id when the demo panel is on | demo panel | demo only |
| `collected_at` | time of collection (≤ 5 min before the event) | phone clock | none |
| `typing.field` | `password` or `pix_amount` (**only these two fields are measured**) | which input | switch "Ritmo de digitação e toque" |
| `typing.sample_size`, `typing.interval_mean_ms`, `typing.interval_stdev_ms` | count, mean and spread of the intervals between text changes | `onChangeText` timestamps only, never content, never single key timings | same switch |
| `typing.pasted` | a change added more than one character at once | same | same switch |
| `touch.tap_count`, `touch.interval_mean_ms`, `touch.interval_stdev_ms` | taps on the flow's screens and the spread between them | tap timestamps, never coordinates | same switch |
| `geo.geohash` | 5-character geohash (about 4.9 × 4.9 km); the orchestrator turns it into a 0.1° cell and drops it | a when-in-use location fix, encoded on the phone | OS location (when in use) + switch |
| `geo.permission` | `granted` / `denied` / `unavailable` | OS | none |
| `network.kind` | `wifi` / `cellular` / `offline` / `unknown` | NetInfo | none |
| `network.wifi_hash` | 16 hex of HMAC-SHA256(install salt, SSID), only on Wi-Fi | SSID, hashed on the phone | Android needs location; **often `null` on iPhone** (Expo Go has no Wi-Fi entitlement) |
| `device.platform`, `device.os_major`, `device.app_version` | `ios`/`android`, OS major, app semver | OS, manifest | none |
| `device.physical` | `false` = emulator | `expo-device` | none |
| `device.rooted` | root check, Android only (`null` on iOS) | `expo-device` | none |

**Never leaves the phone** (ADR-0052 §2): coordinates, an address **or a city name** (reverse
geocoding would send coordinates to Apple or Google), SSID/BSSID/IP, keystrokes and typed
content, touch coordinates, the install salt, `install_id` and `device_secret` in clear (except
the secret once, at binding), camera images, contacts, the phone number.

**Device binding** is not a signal field: on first launch the app creates an `install_id` and a
32-byte `device_secret` in `expo-secure-store`; the bank binds the install after an `allow` or a
passed challenge and keeps only the secret's SHA-256. The orchestrator sees a pseudonymous
`device_id` (`bank-dev-...`).

**Server-side, never from the phone:** SIM swap (carrier check, ADR-0026) and Pix velocity
(`PixVolumeStore`, ADR-0028). The demo panel steers them through the bank backend (scenario
directives, ADR-0052 §3).

**Active vs shadow (ADR-0052 q17):** in the demo only existing signals (device, SIM, bureau, the
Pix limit) change the active decision. The new app signals feed the shadow scorer `rules-v4`
until the PM promotes it. The screens are designed for both.

## Copy keys

- Format: `<flow>.<screen>.<element>[.<variant>]`, lowercase, snake_case segments. Flow
  prefixes: `common`, `onb`, `login`, `home`, `pix`, `credit`, `sec`, `chal`, `demo`, `show`,
  `a11y` (labels that are only read by screen readers).
- Each spec lists the keys with a **draft pt-BR** text so screens read well. The copywriter
  owns the final pt-BR and en-US (`mobile/src/i18n/`), and may rename keys before they ship.
- Placeholders use `{name}`: `{amount}`, `{deadline_time}`, `{first_name}`.
- Money and dates are formatted by `Intl` for the locale, never concatenated in copy.

## Shared states (apply to every working screen)

| State | Pattern | Spec |
|---|---|---|
| Loading | Skeleton of the final layout (no spinner on a full screen); a decision > 1 s shows "Confirmando com segurança..." under the button | components.md |
| Empty | Short sentence + one action, small illustration | components.md |
| Error (ours) | Inline banner with what happened, whether money moved, retry | components.md |
| Offline | Top banner `common.offline.banner`; reads show cached data with "atualizado às {time}"; money actions disabled with the reason | components.md |
| Degraded provider | Never named. The orchestrator answers with more friction or a stop; the app shows that outcome with `common.why.protection_mode` | challenges.md |
| Step-up | challenges.md | challenges.md |
| Denied | challenges.md CHL-20, Pix PIX-24 | challenges.md, pix.md |

## The SIMULADO marker

A 20 pt-high amber pill (`synthetic` tokens, `common.synthetic.badge` = "SIMULADO") shown on:
the splash under the logo; the Home header, right of the greeting; the "Você" tab header;
every receipt (and inside the shared image) with `pix.receipt.synthetic_note` = "Comprovante
simulado. Não vale como pagamento real."; the onboarding welcome. VoiceOver reads it as
"Ambiente simulado. Nenhum dado ou dinheiro é real." (`a11y.synthetic`).
