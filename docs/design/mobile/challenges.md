# Step-up challenges, denied, held and protection-mode screens

**Status:** Draft for PM review · **Kind:** Working · Used by: login.md, pix.md, credit.md,
security-center.md, onboarding.md (selfie)

The orchestrator decides **whether** and **which** factor (FR-4, FR-5). The app only renders
the challenge it is given and reports the attempt. One decision opens one challenge with one
`initial_factor`, a TTL of 5 minutes, 3 attempts and 3 dispatches (ADR-0008). Fallbacks
(failed send, SIM changed, OTP suspended) switch the factor inside the same challenge.

## Shared rules

- **Why first.** Every challenge shows one `common.why.*` sentence (README, "why" categories)
  under the title. A "Por que estou vendo isso?" link opens CHL-30.
- **Never accuse.** No "suspeito", "fraude", "bloqueio" in a challenge.
- **Colour:** accent (cobalt). Red only on CHL-20/21 and only for the icon frame, not the page.
- **Close (✕) asks first** (CHL-23). Cancelling a Pix or credit challenge leaves the money
  where it was and returns to the review screen; cancelling a login challenge returns to LOG-01.
- **No answer is ever stored or logged by the app** (ADR-0008 rule 4): OTP codes and PINs live
  in component state only; face captures are uploaded to the (simulated) biometrics provider
  and deleted from the device right after; only the provider reference is sent onward
  (ADR-0031, rule 9).
- **Idempotency:** every dispatch and attempt call carries an `Idempotency-Key`; a retry after
  a network error reuses it.
- **Signals while challenged:** none new. Challenge answers go to `/v1/challenges` through the
  bank backend; `app_signals` ride only on decisions (ADR-0052 §2).
- **Why sentence:** the bank backend sends the `why_category` (README; to be specified in 5.3).

---

## CHL-01 Transactional password (factor `transactional_password`, assurance LOW)

**Purpose:** confirm a low-risk step with the 4-digit transaction password set in onboarding.
**Layout:** bottom sheet (90% height), title, why sentence, 4 dots, PinPad, "Esqueci minha
senha" link.

| State | Behaviour |
|---|---|
| Default | Pad active, focus on dots |
| Verifying | Dots pulse once (static with reduced motion), pad disabled |
| Wrong | Dots clear, `error` haptic, "Senha incorreta. Você tem mais {n} tentativas." |
| Last attempt | Same, plus "Na próxima, vamos confirmar de outro jeito" only if the backend says a fallback exists, otherwise no promise |
| Exhausted | Sheet closes to CHL-21 |
| Offline | Pad disabled, banner `common.offline.banner` |

Biometric shortcut: if the customer enabled "Usar biometria para confirmar" in onboarding, the
native prompt (Face ID / BiometricPrompt) opens first and unlocks the stored password from the
keystore; it falls back to the pad on cancel. This is a local convenience, not the orchestrator
factor `face_biometrics` (see Q-A5).

| Key | Draft pt-BR |
|---|---|
| `chal.password.title` | Digite sua senha de 4 dígitos |
| `chal.password.forgot` | Esqueci minha senha |
| `chal.password.wrong` | Senha incorreta. Você tem mais {n} tentativas. |
| `a11y.chal.password.dots` | {n} de 4 dígitos digitados |

## CHL-02 Code by SMS or WhatsApp (factors `otp_sms`, `otp_whatsapp`, SUBSTANTIAL)

**Purpose:** confirm with a 6-digit code sent to the registered phone.

```
 ✕
 (message icon)
 Enviamos um código para você
 Para proteger seu Pix, confirme que é você.          <- why (common.why.*)
 Por WhatsApp para (11) •••••-4321                    <- channel + masked phone
 [ _ ][ _ ][ _ ][ _ ][ _ ][ _ ]
 Não recebeu? Reenviar em 0:30                        <- then "Reenviar código" (n of 3)
 Por que estou vendo isso? >
 [            Confirmar             ]                 <- auto-submits on 6th digit too
```

| State | Behaviour | Key |
|---|---|---|
| Sending | Skeleton under the title, "Enviando código..." | `chal.otp.sending` |
| Sent | Boxes active, autofill (iOS one-time code, Android SMS User Consent) | `chal.otp.sent_title` |
| Verifying | Boxes dim, inline indicator | `chal.otp.verifying` |
| Wrong | Error haptic, single shake, "Código incorreto. Você tem mais {n} tentativas." | `chal.otp.wrong` |
| Resend cooldown | 30 s (Q-H1), then "Reenviar código"; after 3 sends the link disappears with "Você já pediu 3 códigos." | `chal.otp.resend`, `chal.otp.resend_limit` |
| Expired (TTL) | "Este código expirou." + "Começar de novo" (new decision) | `chal.otp.expired` |
| Send failed (fallback) | CHL-05 replaces the area, the factor changes | `chal.switch.*` |
| Offline | Boxes disabled; the code typed is kept | `common.offline.banner` |

| Key | Draft pt-BR |
|---|---|
| `chal.otp.title` | Enviamos um código para você |
| `chal.otp.channel.sms` | Por SMS para {masked_phone} |
| `chal.otp.channel.whatsapp` | Por WhatsApp para {masked_phone} |
| `chal.otp.never_share` | Nunca compartilhe este código. A Buckyou nunca pede códigos por telefone. |
| `a11y.chal.otp.field` | Código de 6 dígitos |

The "never share" line is fixed on this screen: the attack matrix (ADR-0025) shows OTP is
defeated by fake-call-centre scams, so the anti-scam line is part of the design, not optional.

## CHL-03 Face check (factor `face_biometrics`, HIGH, 1:1 with the enrolled face)

**Purpose:** confirm identity with a short selfie compared with the face enrolled at
onboarding.

Steps: **intro** (why + 3 tips: good light, no glasses or cap, phone at eye level) →
**camera permission** if not granted (our explainer, then the OS dialog) → **capture** (oval
guide, live hints "Aproxime um pouco", auto-capture when steady; simulated liveness: "Pisque
devagar") → **processing** ("Conferindo...", ≤ 3 s typical; the provider runs outside the
300 ms decision budget) → **result**.

```
 ✕                                    
   ┌───────────────────────────┐
   │        ╭─────────╮        │   <- oval guide, accent stroke; turns ok-green when aligned
   │       (  camera   )       │      (also text: "Rosto enquadrado")
   │        ╰─────────╯        │
   └───────────────────────────┘
   Centralize seu rosto no contorno       <- live hint, polite live region
   [   Tirar foto   ]                      <- manual capture for screen-reader users
```

| State | Behaviour |
|---|---|
| Intro | Primary "Começar", tertiary "Agora não" (cancels, CHL-23) |
| Permission denied | "Precisamos da câmera para confirmar que é você." + "Abrir ajustes" + "Agora não". No lower factor is offered: the orchestrator asked for HIGH. |
| Capturing | Auto-capture when steady 1 s; manual button always available; VoiceOver/TalkBack: hints are spoken, haptic `selection` when the face is aligned |
| Processing | Static frame of the oval + label; not dismissable |
| Passed | `success` haptic, check, returns to the flow (Pix completes, login enters) |
| Not matched (attempt left) | "Não conseguimos confirmar. Vamos tentar de novo?" + tips; attempts left |
| Exhausted | CHL-21. On a `profile_change`, this suspends codes by SMS/WhatsApp (ADR-0027): CHL-21 variant B |
| Provider slow (> 6 s) | "Está demorando mais que o normal." + keep waiting; a provider error does not use an attempt (ADR-0008 rule 5) |

| Key | Draft pt-BR |
|---|---|
| `chal.face.title` | Vamos confirmar pelo seu rosto |
| `chal.face.tips` | Lugar iluminado, sem óculos escuros ou boné, celular na altura dos olhos. |
| `chal.face.hint.center` | Centralize seu rosto no contorno |
| `chal.face.hint.closer` | Aproxime um pouco |
| `chal.face.hint.blink` | Pisque devagar |
| `chal.face.processing` | Conferindo... |
| `chal.face.retry` | Não conseguimos confirmar. Vamos tentar de novo? |
| `chal.face.privacy` | A foto é usada só para esta confirmação e apagada do celular em seguida. |

## CHL-04 Selfie checked with the official base (factor `face_bureau`)

Same screens as CHL-03, used when the customer has no enrolled face (ADR-0031 C) and at
onboarding (ONB-07). Different copy: it explains the face is compared with the official
document base and, if it passes, becomes the face used in future checks. A failure goes to
manual review (not a deny): show CHL-22 "Vamos analisar" variant.

| Key | Draft pt-BR |
|---|---|
| `chal.selfie.title` | Uma selfie para confirmar sua identidade |
| `chal.selfie.body` | Vamos comparar com a base oficial de documentos. Se der certo, ela passa a ser usada nas próximas confirmações. |

## CHL-05 Factor switched (fallback inside the challenge)

When the backend records a `fallback`, the factor area cross-fades to the new factor and a
neutral info line explains, without blame:

| Cause (reason code) | Key | Draft pt-BR |
|---|---|---|
| Send failed | `chal.switch.send_failed` | Não conseguimos enviar o código agora. Vamos confirmar de outro jeito. |
| `SIM_CHANGED_RECENTLY` / `SIM_CHECK_UNAVAILABLE` | `chal.switch.sim` | Para sua segurança, desta vez não vamos usar código por SMS ou WhatsApp. |
| `OTP_SUSPENDED_FACE_REQUIRED` | `chal.switch.otp_suspended` | Para voltar a receber códigos, confirme pelo seu rosto. |
| `NO_ELIGIBLE_FACTOR` | (goes to CHL-21 or review) | |

## CHL-06 Two steps (code and face)

The orchestrator today opens one factor per challenge. If the PM wants "OTP and face" (brief),
the shell supports a stepper "1 de 2" with the same screens in sequence. **Needs a rule and an
API shape (Q-P3).** Until then the app never shows two factors for one decision.

## CHL-20 Denied

**Purpose:** a calm, final stop with a safe next step. Used for login deny; Pix and credit
have their own variants (PIX-24, CRD-09) built on this one.

```
 (shield icon in a soft danger-bg circle)
 Não conseguimos concluir agora
 Por segurança, esta operação não foi feita.
 Seu dinheiro continua na sua conta.          <- always for money flows
 ─────────────────────────────────────
 O que você pode fazer
  • Tentar de novo mais tarde
  • Usar o celular de sempre, se puder
  • Falar com a gente pelo chat
 [        Voltar ao início       ]
     Não fui eu: proteger minha conta  >      <- to SEC-30 report fraud
```

- No reason code, no "risk", no "fraude detectada". `error` haptic once. a11y role alert on
  the title.
- Variant **login**: "Não conseguimos confirmar seu acesso" + "Recuperar acesso" (LOG-20).

| Key | Draft pt-BR |
|---|---|
| `chal.denied.title` | Não conseguimos concluir agora |
| `chal.denied.body` | Por segurança, esta operação não foi feita. |
| `chal.denied.money_safe` | Seu dinheiro continua na sua conta. |
| `chal.denied.next.title` | O que você pode fazer |
| `chal.denied.next.retry_later` | Tentar de novo mais tarde |
| `chal.denied.next.usual_phone` | Usar o celular de sempre, se puder |
| `chal.denied.next.chat` | Falar com a gente pelo chat |
| `chal.denied.not_me` | Não fui eu: proteger minha conta |

## CHL-21 Challenge not completed (attempts exhausted, expired, no factor left)

Fail-safe outcome (ADR-0008 rule 6): deny for login and Pix, review for credit.
- **A (attempts used):** "Não foi possível confirmar que é você" + CHL-20 next steps.
- **B (face failed on a profile change):** same, plus a quiet info card: "Por segurança,
  pausamos os códigos por SMS e WhatsApp. Eles voltam quando você confirmar pelo rosto."
  (`chal.failed.otp_paused`, ADR-0027).
- **C (expired):** "O tempo para confirmar acabou" + "Tentar de novo" (new decision, new
  idempotency key).

## CHL-22 Protection mode (degraded providers)

The app never names a provider. When the decision carries degraded reasons, the challenge or
stop simply uses `common.why.protection_mode` ("Estamos com uma checagem a mais por
precaução."). For a high-value Pix denied on degradation (policy `high_value_on_degraded =
deny`), PIX-24 variant "Tente em alguns minutos". For credit sent to review on degradation,
CRD-08.

Variant **"Vamos analisar"** (selfie failed at CHL-04, `FACE_NOT_ENROLLED`, new account face
inconsistent): "Vamos analisar seu pedido" + what happens next + where to follow.

## CHL-23 Cancel confirmation

Dialog (native `Alert` on both platforms): "Cancelar esta confirmação?" / "O Pix não será
enviado." / buttons "Continuar confirmando" (default, bold) and "Cancelar". Android back and
iOS swipe-back open it too.

## CHL-30 "Por que estou vendo isso?" sheet

Body (draft): "A Buckyou confere cada acesso e cada Pix em segundos, olhando sinais do seu
celular, como o aparelho, a cidade aproximada e o ritmo de digitação. Quando algo foge do seu
padrão, pedimos uma confirmação. Não quer dizer que você fez algo errado." + the specific why +
link "Ver o que protegemos" (SEC-40). Key prefix `chal.why_sheet.*`.
