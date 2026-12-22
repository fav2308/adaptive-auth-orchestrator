# Component library

**Status:** Draft for PM review · Tokens: [`tokens.ts`](tokens.ts) · Brand: [`brand.md`](brand.md)

Every component uses tokens only (no hex, no raw sizes). Each lists its anatomy, variants,
states, accessibility and haptics. Component names are proposals for `mobile/src/ui/`.

**Universal rules**
- Minimum touch target 48 x 48 pt (`layout.hitTargetMin`); smaller visuals use `hitSlop`.
- Pressed state: `accentPressed` or a 6% overlay of `text`; never only a colour change on a
  state that carries meaning.
- Disabled: 40% opacity **plus** `accessibilityState={{ disabled: true }}` and, where the
  reason is not obvious, a helper line saying why (e.g. offline).
- Focus (keyboard, Switch Control, Android D-pad): 2 pt `focus` ring with 2 pt gap.
- Text never truncates at large font sizes; rows grow, buttons wrap to two lines.

## 1. Buttons

| Variant | Use | Look |
|---|---|---|
| `Button.primary` | The one main action of a screen | `accentStrong` fill, `onAccent` label, 56 pt, `radius.md`, full width |
| `Button.secondary` | Alternative action | `accentBg` fill, `accent` label |
| `Button.tertiary` | Low-emphasis (Cancelar, Agora não) | text only, `accent`, 48 pt target |
| `Button.destructive` | Irreversible stop chosen by the customer (report fraud, remove device) | `dangerStrong` fill, `onDanger` label |
| `Button.icon` | Close, back, hide balance | 24 pt icon, 48 pt target, label required |

States: default, pressed, disabled, **loading** (label replaced by a 3-dot inline indicator and
the label kept for screen readers: "Confirmando, aguarde"; the button stays the same width),
**success** (only on the Pix confirm hold-to-send, see §9).

- One primary per screen. In bottom-anchored layouts the primary sits above the home indicator
  with 16 pt padding and moves above the keyboard.
- Haptic: `confirm` on a primary that moves money or sends a request; none on navigation.
- a11y: role `button`; label is the visible text; hint only when the result is not obvious
  (`a11y.pix.confirm.hint` = "Envia o Pix. Pode pedir uma confirmação.").

## 2. Inputs

### 2.1 `TextField`
Label above (always visible, never placeholder-only), 56 pt field, `borderStrong` 1 pt border
(3.48:1 light, 3.64:1 dark), `radius.sm`, helper or error line below. States: default,
focused (2 pt `accent` border), filled, error (`danger` border + icon + message), disabled,
read-only (`surface2`, no border). Error text is announced (`accessibilityLiveRegion="polite"` /
`AccessibilityInfo.announceForAccessibility`).

Variants: `cpf` (mask 000.000.000-00, numeric keyboard), `phone` (+55 (00) 00000-0000), `email`
(email keyboard, `autoComplete="email"`), `password` (secure, show/hide toggle with label
"Mostrar senha"), `search`.

**Typing signal capture** (`typing.*`, ADR-0052 §2) is attached by a prop `captureCadence` on
exactly two fields: the password (`typing.field = "password"`) and the Pix amount
(`"pix_amount"`). It records only the time of each text-length change (`onChangeText`), never
the content or a single key timing; a change that adds more than one character sets `pasted`.

### 2.2 `AmountInput`
```
            Quanto você quer enviar?
              R$ 1.250,00            <- amountXL, tabular, grows from the right (cents first)
        Saldo disponível R$ 4.320,18 <- footnote, muted; tap toggles hide
   [ R$ 50 ] [ R$ 100 ] [ R$ 200 ]   <- suggestion chips (optional)
   ┌──────────────────────────────┐
   │      custom numeric pad      │  <- in-app pad (not the system keyboard) so cadence
   │  1   2   3                   │     capture and layout are identical on iOS and Android
   │  4   5   6                   │
   │  7   8   9                   │
   │  ,   0   ⌫                   │
   └──────────────────────────────┘
```
- Cents-first entry ("125000" → R$ 1.250,00), as Brazilian apps do. Max 2 decimals. `Decimal`
  semantics: the engineer keeps the value as an integer of cents or a string, never a float.
- Inline messages under the amount: over balance (`danger`), over the Pix limit (`warning`
  with a link to Security center), new-account window close to its limit (`warning`, see
  pix.md PIX-11).
- a11y: the amount is a single live element ("Valor: mil duzentos e cinquenta reais");
  pad keys are buttons with labels ("apagar"); with a hardware keyboard or screen reader
  preferring a system keyboard, the field accepts the system numeric keyboard instead.
- Haptic: `selection` on each key (off when the OS haptics setting is off).

### 2.3 `PixKeyInput`
Single field that detects the key type as the customer types: CPF (11 digits), CNPJ (14),
phone (+55...), email (contains @), random key (UUID). A chip under the field shows the
detected type ("Chave: Celular") and can be tapped to choose the type manually. A paste
button reads the clipboard **only when tapped** (no automatic clipboard reading; iOS shows its
paste banner). States: empty, typing, detected, invalid format, looking up (inline skeleton of
the recipient card), found, not found.

### 2.4 `OtpInput`
6 boxes, `type.otp`, `textContentType="oneTimeCode"` (iOS autofill) and SMS Retriever / User
Consent API on Android (Q-A4). Paste fills all boxes. States: empty, typing, verifying (boxes
dim, inline indicator), wrong (boxes `danger` border, one 4 pt shake skipped with reduced
motion, `error` haptic, message with attempts left), expired, locked. a11y: one field
("Código de 6 dígitos"), not six.

### 2.5 `PinPad` (transactional password)
4 dots + numeric pad (same pad as AmountInput, fixed layout: shuffled digits hurt
accessibility and add little protection on a personal phone). Dots never reveal digits.
Captures `typing.*` with `field = "password"` when used for login (timing only).

## 3. Cards

| Component | Anatomy | Notes |
|---|---|---|
| `BalanceCard` (hero) | Overline "Saldo em conta", amount `amountL` `onHero`, eye toggle, "Ver extrato" link | Gradient `heroTop`→`heroBottom`, `radius.lg`. Hidden: "R$ ••••••" and a11y "Saldo oculto". |
| `ProtectedCard` | Shield icon (`ok`), title, one-line state, "Ver o que protegemos" | States: protected, attention (a recent new device or SIM change), limited (permissions off, "Proteção básica"). Never red. |
| `InfoCard` | Icon, title, body, optional action | Plain `surface`, `elevation[1]` in light, border in dark. |
| `ProductTile` | Icon, name, one line, optional "Em breve" tag | Grid of 2 on Home "Produtos". |
| `RecipientCard` | Avatar initials, name (partially masked), bank name (synthetic), key type and masked key | Bank names are SYNTHETIC ("Banco Exemplo 001"). |
| `SummaryCard` | Key/value rows (Para, Valor, Data, Chave, Tarifa) | Used on review and receipts. |

## 4. List items

`ListItem`: leading icon/avatar (40 pt), title (`bodyStrong`), subtitle (`footnote muted`),
trailing amount or chevron or switch. Min height 64 pt. Variants: `transaction` (amount green
for incoming with "+" sign **and** an arrow icon, never colour alone), `device` (this phone tag),
`login` (city, time, device), `setting` (switch), `navigation` (chevron). Swipe actions are not
used (hidden gestures); actions go in the detail screen.

## 5. Bottom sheets

`Sheet` (Gorhom-style or native `presentation: 'formSheet'` on iOS): grabber, title, body,
actions. Heights: content-fit or 90%. Scrim `scrim`. Dismiss: swipe down, tap scrim, back
button; **not dismissable** while a decision or challenge request is in flight (the grabber
hides). Focus moves to the title on open and returns to the trigger on close. Used for:
password challenge, "why am I seeing this", permission explainer, confirm cancel, filters.

## 6. Challenge screens

Shared shell for every step-up (details in challenges.md):

```
 ┌─────────────────────────────────┐
 │ ✕                         1 de 2│  <- close asks to cancel; step counter only for multi-step
 │                                 │
 │   (shield-check icon, accent)   │
 │   Confirme que é você           │  <- title2
 │   É a primeira vez deste        │  <- body: the WHY, one sentence (common.why.*)
 │   celular na sua conta.         │
 │                                 │
 │   [ factor area: OTP / face /   │
 │     password / binding ]        │
 │                                 │
 │   Por que estou vendo isso? >   │  <- opens sheet with longer explanation
 │                                 │
 │ [        Continuar            ] │
 │      Usar outra forma           │  <- only when the backend offers a fallback
 └─────────────────────────────────┘
```
Rules: accent icon, never danger; the why sentence is mandatory; no countdown unless the
challenge TTL (5 min, ADR-0008) has < 60 s left, then a quiet `muted` line "O código expira
em 0:45" with an option to resend; attempts left shown only after a wrong attempt.

## 7. Status banners

`Banner` inline at the top of the content (not floating): icon + title + body + optional
action. Variants map to tokens: `info` (accent), `warning` (held, limit close), `danger`
(denied, blocked), `ok` (released, done), `offline` (neutral `surface2` with a cloud-off icon).
a11y: `accessibilityRole="alert"` for danger and offline when they appear after an action;
`polite` live region otherwise.

`StatusPill`: small label with dot + text, e.g. "Em análise" (warning), "Enviado" (ok), "Não
enviado" (danger), "SIMULADO" (synthetic), "Em breve" (neutral).

## 8. Skeletons, progress, toasts

- `Skeleton`: blocks in `skeleton` with a 1.4 s shimmer to `skeletonHighlight`; static with
  reduced motion. Shapes match the final layout. a11y: the container is announced once as
  "Carregando" (`a11y.common.loading`).
- `DecisionProgress`: under a primary button when a decision takes > 1 s: "Confirmando com
  segurança..." (`common.progress.deciding`). After 8 s: "Está demorando mais que o normal.
  Seu dinheiro só sai depois da confirmação." with "Continuar esperando". The app never
  resends a state-changing call without the same `Idempotency-Key`.
- `Toast`: bottom, 4 s, for non-critical confirmations only ("Chave copiada"). Never used for
  errors that need action or for security outcomes. Announced politely.

## 9. Hold-to-confirm (Pix confirm)

The Pix review uses a normal primary button "Enviar Pix" (tap), not a slider, plus the native
biometric/password only when the orchestrator asks. Reason: sliders and long-presses are hard
with motor impairments and screen readers, and the decision already handles risk. On success
the button morphs into a check (480 ms, `success` haptic) before the receipt.

## 10. Navigation

- `TabBar`: 4 items, icon + label always (no icon-only), 64 pt, selected = filled icon +
  `accent` label + "selected" state.
- `Header`: large title on iOS (collapsing), standard top app bar on Android; back chevron or
  arrow per platform; right slot for one icon.
- `Stepper` (onboarding): "Etapa 3 de 7" text + thin progress bar; a11y reads the text.

## 11. Empty and "em breve"

`EmptyState`: illustration (decorative), title, body, one action.
`ComingSoon`: used by every showcase product: the screen is fully drawn, the actions are
visibly disabled with an "Em breve" pill, and tapping one opens a small sheet
(`show.coming_soon.title` = "Isso ainda está chegando", body "Este produto é só uma vitrine
neste app de demonstração.") and a single "Entendi" button. No fake waiting list.

## 12. Haptics map (expo-haptics)

| Moment | Haptic |
|---|---|
| Key on amount/PIN pad, chip selected, toggle | `selection` |
| Primary money action tapped (Enviar Pix, Contratar) | `confirm` |
| Pix sent, challenge passed, account ready | `success` |
| Step-up appears | none: a check is not an alarm |
| Held for review | `warning` |
| Wrong OTP / face not matched / denied | `error` |

Respect the OS setting; Android uses `performHapticFeedback` equivalents through expo-haptics.

## 13. Screen reader conventions

- Every screen sets the title as the first focus and announces it.
- Amounts are read as currency ("mil duzentos e cinquenta reais"), CPFs masked are read as
  "CPF terminado em 45", keys masked as "chave celular terminada em 9876".
- Decorative images `accessible={false}`; icons inside a labelled button are hidden.
- Groups: a `ListItem` is one focusable element with a combined label; its actions exposed
  as `accessibilityActions` (e.g. "Remover aparelho").
- Live regions for: decision result, OTP verification, held-Pix countdown changes (every 5
  minutes, not every second).
