# Buckyou app: experience design (Phase 5, step 5.4)

**Status:** Draft for PM review · **Owner:** mobile-designer · **Date:** 2026-12-22
**Platform:** React Native + Expo (iOS and Android), pt-BR first, light and dark.

Buckyou is a **fictitious** digital bank whose app feeds the adaptive authentication
orchestrator with real events: login, Pix, credit request and profile change (device binding).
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
   signals leave it: cadence statistics, a coarse city, a hashed network id, device flags.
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
  Unlock -- login event --> Decision{Orchestrator}
  NewDevice -- login event --> Decision
  Decision -- allow --> Home
  Decision -- step_up --> Challenge[[challenges.md]]
  Challenge -- passed --> Home
  Challenge -- "new device passed" --> Bind[LOG-14 Device binding: profile_change]
  Bind --> Home
  Decision -- deny --> Denied[CHL-20 Access denied]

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
| Onboarding | Working | none today (see Q-O1); ends with the first `login` | Face enrolled against the face bureau (ADR-0031, ADR-0032) |
| Login, unlock, new device | Working | `login`; device binding as `profile_change` (Q-O2) | |
| Home | Working | none (reads) | Shows the protection state |
| Pix send | Working | `pix` | Allow, step-up, deny, held with deadline (ADR-0034), new-account limit (ADR-0028) |
| Credit request | Working | `credit_request` | Review without deadline |
| Security center | Working | `profile_change` for removing a device or changing limits (Q-S1) | |
| Demo scenario panel | Working (demo) | overrides signals of the next events | DEMO badge |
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

**Customer-facing "why" categories.** Reason codes never reach the screen. The app maps them
to six plain categories, each with one sentence (copy keys `common.why.*`); the mapping must be
agreed with ADR-0052 (Q-A1):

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

## Signals vocabulary (generic, to align with ADR-0052)

Collected on the phone; only the **derived** value leaves it. Each flow spec lists, per screen,
which of these are collected and which event they ride on.

| Signal (generic name) | Read on the phone | What leaves the phone | Permission |
|---|---|---|---|
| `device.binding` | Install key pair in the secure enclave / keystore | Binding id + signature, bound yes/no | none |
| `device.flags` | Emulator, root/jailbreak, debugger, OS and app version | Booleans and versions | none |
| `location.coarse` | OS location, reduced accuracy | City or geohash (about 11 km, ADR-0023) | Location "while using", approximate is enough |
| `network.hash` | Current Wi-Fi identifier or carrier network | Salted hash, network type (wifi/cellular) | Location on Android and iOS for Wi-Fi id (Q-A3) |
| `behavior.typing` | Key-down/up timing on chosen fields (password, amount, key) | Count, mean and spread of intervals, corrections, paste yes/no. **Never which keys.** | none |
| `behavior.touch` | Tap duration, swipe speed on the session | Mean and spread | none |
| `behavior.motion` | Accelerometer/gyroscope while a form is open | "Held in hand" vs "resting", motion variance | Motion (iOS shows no prompt; Android none) |
| `session.flow` | Time from screen open to confirm, screens visited | Durations and counts | none |
| `sim.change` | **Not read by the app.** The orchestrator asks the carrier (ADR-0026) | n/a | n/a |

## Copy keys

- Format: `<flow>.<screen>.<element>[.<variant>]`, lowercase, snake_case segments. Flow
  prefixes: `common`, `onb`, `login`, `home`, `pix`, `credit`, `sec`, `chal`, `demo`, `show`,
  `a11y` (labels that are only read by screen readers).
- Each spec lists the keys with a **draft pt-BR** text so screens read well. The copywriter
  owns the final pt-BR and en-US (`mobile/src/i18n/`), and may rename keys before they ship.
- Placeholders use `{name}`: `{amount}`, `{deadline_time}`, `{city}`, `{first_name}`.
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
