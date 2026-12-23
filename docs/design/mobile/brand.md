# Orla brand foundations

**Status:** Draft for PM review · **Owner:** mobile-designer · **Date:** 2026-12-22
**Name chosen by the PM on 2026-12-22** (see [naming.md](naming.md)). A trademark, INPI and
domain search is the PM's responsibility before any public use.

Orla is a **fictitious** digital bank. It exists to feed the adaptive authentication
orchestrator with realistic events. Nothing here may resemble a real bank's name, logo, colours,
mascot or screens. Every person, CPF, key and balance shown is SYNTHETIC.

## 1. Name and personality

**The name.** *Orla* is the seafront: the strip where the city meets the sea, the most Brazilian
everyday place, open to everyone. It is also an **edge that protects**: the line that holds the
land and lets the sea come close without taking anything. That is the bank's security promise:
a calm boundary around your money, not a wall and not an alarm. It reads the same in pt-BR
("ÓR-la") and English ("OR-la"), with no other meaning in either. In copy it is feminine and
takes the article in pt-BR ("a Orla nunca pede códigos por telefone").

Orla is the friend who is good with money and good with security: calm, quick, a little
playful, never smug. It talks to you, not at you.

| Is | Is not |
|---|---|
| **Clear**: one idea per screen, the action first | Clever at the cost of understanding |
| **Calm**: security is explained, never shouted | Alarmist (no red screens for a routine check) |
| **Respectful**: assumes good faith, never accuses | Suspicious ("atividade suspeita na sua conta") |
| **Fast**: zero-friction when risk is low | Ceremonial (no extra taps "for safety theatre") |
| **Honest**: says what it reads and what leaves the phone | Vague ("usamos seus dados para melhorar") |
| **Warm**: small moments of delight after real progress | Childish or meme-driven |

Brand line (internal, draft for the copywriter): **"Seguro sem drama."** (Safe without drama.)

## 2. Logo concept

**The mark** (`brand/orla-mark.svg`): a white **ring** on a cobalt tile with soft corners. The
ring is open at the upper right, and a small **pitaya spark** sits in that opening.

- The **ring** is the "o" of orla and the account: a closed, calm space around your money.
- The **opening** is the edge of the shore: the bank lets you in and out freely.
- The **spark** is the sun on the horizon and the "live" signal: the bank is quietly paying
  attention, exactly at the edge. It is the only pitaya element in the logo and it may
  animate once (a single soft pulse) on the splash screen, never in a loop.

Geometry (64-pt tile): radius 18 tile; ring centred, radius 14, stroke 8, round caps, open
from -85° to -5°; spark radius 4 on the ring's path at -45°.

**The wordmark:** "orla", always lowercase, Inter Bold with -0.03 em tracking. Before
shipping, the mobile engineer outlines it to paths (react-native-svg) so it never depends on an
installed font.

**Usage rules**
- Clear space around the mark: 1/4 of its width. Minimum size: 24 pt (mark), 80 pt (lockup).
- On cobalt or photos: white tile with a cobalt ring (inverse mark); the spark stays pitaya. On
  dark theme: the cobalt tile stays; the wordmark turns `text` (#E8EDF5).
- Never: close the ring, move the spark inside or outside the ring, recolour the tile with a
  state colour, add a gradient to the wordmark, or combine it with any real bank's symbol.
- App icon: the mark alone, full-bleed cobalt (iOS and Android adaptive icon; the Android
  foreground keeps the ring and spark inside the 66% safe zone).

**Originality check.** The palette pairs cobalt with a pink spark; the main Brazilian and
global digital banks own purple, orange, black/carbon, bright greens, coral, teal and yellow.
The mark is an open ring with a spark, not a closed letter in a circle, not a wave or a
lighthouse, not a stylised animal, not a card shape. Before public use, the PM's trademark
search should include figurative marks (open rings are a common shape).

## 3. Colour system

Full values, both themes and the contrast table are in [`tokens.ts`](tokens.ts).

| Role | Name | Light | Dark | Meaning |
|---|---|---|---|---|
| Brand + action | **Cobalto** (`accent`) | #2347D6 | #8FA6FF text, #3A5CF0 fill | Buttons, links, navigation, step-up |
| Brand spark | **Pitaya** (`brand.pitaya`) | #C81E63 | #FF6FA5 | Logo spark, illustration highlights. **Never a state.** |
| Notice | `warning` (amber) | #8A5A00 | #F2B53D | A deadline running (held Pix), a limit close |
| Blocked | `danger` (red) | #B42318 | #FF8A8A | Denied, blocked, report fraud, a deadline passed |
| Done | `ok` (green) | #067647 | #46D19A | Sent, protected, released |
| Environment | `synthetic` (amber) | as `warning` | as `warning` | The "SIMULADO" marker, as the dashboard's SYNTHETIC badge |
| Demo tool | `demo.*` (hazard yellow on near-black) | same | same | Only in the scenario panel |

**Rules (shared with the dashboard, ADR-0042):** one hue, one meaning; no state by colour
alone (every coloured state has an icon and a word); the step-up uses the action colour,
because a check is a step forward, not an alarm. Red is reserved for a real stop.

**Why the step-up is blue, not amber:** amber already means "a clock is running" (held Pix). A
face check is a routine step; painting it amber would make the customer feel watched.

## 4. Typography

- **Inter** (OFL-1.1) for everything, tabular figures for amounts (`fontVariant:
  ['tabular-nums']`), so digits do not jump while the amount is typed.
- **JetBrains Mono** (OFL-1.1) for identifiers: the end-to-end id on a receipt, the OTP
  boxes, the demo panel.
- Both bundled with `expo-font` (`@expo-google-fonts/inter`, `@expo-google-fonts/jetbrains-mono`),
  same families as the dashboard: one product.
- Scale in `tokens.ts` (`type`). Body is 16 pt minimum. Every style scales with the system text
  size up to its `maxFontSizeMultiplier`; amounts cap lower (1.4x) and wrap to two lines rather
  than truncate.
- Sentence case everywhere. Overlines (11 pt, tracked, uppercase) only for section labels.

## 5. Iconography

- **Style:** outline, 1.75 pt stroke, rounded caps and joins, 24 pt grid with 2 pt padding,
  filled variant only for the selected tab. Corners echo the mark's soft radius.
- **Source:** an open-source set with a permissive licence (Lucide, ISC) for the base, plus a
  small custom set drawn in the same grammar: Pix-like transfer arrows (generic "two arrows in
  a diamond" is the Central Bank's Pix symbol; use it **only** if its usage guide allows a
  simulated app, otherwise our own "arrows exchange" glyph; see `open-questions.md` Q-B2),
  shield with check (protected), shield with clock (held), phone with link (trusted device),
  fingerprint/face (biometrics), wave (typing rhythm), pin (coarse location), Wi-Fi with lock
  (network hash).
- Icons never carry meaning alone: each has a label or an `accessibilityLabel`.

## 6. Illustration

- **Flat geometry built from the mark's primitives:** open rings, horizon lines and sparks; cobalt and
  ink on paper, pitaya only as the spark. No people's faces (avoids "this looks like me" and
  any likeness to real persons), no mascots.
- Used sparingly: onboarding welcome, account ready, empty states, "em breve" showcase
  screens, the protected card. Never on a step-up, deny or error screen: those are calm text
  and one icon.
- Every illustration is decorative (`accessible={false}`); the meaning is always in the text.

## 7. Motion

| Principle | In practice |
|---|---|
| **Motion explains, never decorates** | A sheet rises from where it was called; the receipt slides up from the confirm button. |
| **Fast by default** | 120 to 200 ms for UI; 320 ms for screen transitions; 480 ms only for a success moment. |
| **One delight per journey** | The Pix success check draws once (480 ms) with a success haptic. Nothing loops after success. |
| **Security moments are still** | Step-up, deny and held screens fade in; no bounce, no shake. A wrong OTP shakes the boxes once, 4 pt, with an error haptic and a text message (shake is skipped with reduced motion). |
| **Waiting is honest** | Skeletons for content, a progress label for decisions longer than 1 s ("Confirmando com segurança..."), never a fake progress bar. |
| **Reduced motion is a first-class mode** | Every transform becomes a 120 ms cross-fade; loops stop (shimmer, face-oval pulse, splash spark). |

Durations, easings and springs are in `tokens.ts` (`duration`, `easing`, `spring`); haptics
mapping in `components.md`.

## 8. Voice hints for the copywriter

The copywriter owns the words (`docs/design/voice-and-tone.md`). The design relies on:
- "você", short sentences, the action first;
- a check always says **why** in one sentence and **what happens next**;
- never "suspeito", "fraude na sua conta", "bloqueado por segurança" as the first words to a
  customer; say what we did to protect them and what they can do;
- money: "R$ 1.234,56" (pt-BR), always with the currency.
