# Pix send

**Status:** Draft for PM review, aligned with ADR-0052 · **Kind:** Working
**Entry points:** Home quick action "Pix"; "Pix" tab; "Fazer de novo" on a transaction;
a contact in recents.
**Orchestrator event:** one `pix` decision (consumer `bank-app`, through the bank backend) when
the customer taps "Enviar Pix" on PIX-12.
Everything before it is local or a read (key lookup). The decision carries an
`Idempotency-Key` generated when PIX-12 opens and reused on every retry of the same send.

## Every outcome, at a glance

| Decision | Detail | Screen |
|---|---|---|
| `allow` | — | PIX-21 Sent → PIX-30 Receipt |
| `step_up` | password / OTP / face / selfie | PIX-22 (challenges.md) → PIX-21 or PIX-24 |
| `step_up` two factors | only if the PM approves Q-P3 | PIX-23 |
| `deny` | score band, security floor, degraded high-value, challenge failed | PIX-24 (variants A-D) |
| orchestrator unreachable at the bank | the bank denies, never queues (ADR-0052 q1) | PIX-24 B |
| `manual_review` | new-account limit (ADR-0028) or volume unavailable | PIX-25 Held, deadline (ADR-0034) |
| review result | `released` / `denied` / `expired` | PIX-21 (released note) / PIX-24 C / PIX-24 D |

## Signals collected in this flow

| Screen | Signals (derived only) |
|---|---|
| PIX-02 key | `touch.*` (taps). The key field is **not** measured: `typing.field` allows only `password` and `pix_amount` |
| PIX-10 amount | `typing.*` with `typing.field = "pix_amount"` (sample size, interval mean and spread, `pasted`), `touch.*` |
| PIX-12 review | `touch.*` |
| Sent with the event | `app_signals`: the above + `geo.*`, `network.*`, `device.*`, `source`/`scenario`. Transaction facts from the bank: amount (`Decimal` string) and the recipient key; other facts are Q-A7. **Pix velocity is server-side** (`PixVolumeStore`), never from the phone |

## Flow

```mermaid
flowchart TD
  P01[PIX-01 Pix hub] --> P02[PIX-02 Key or contact]
  P02 --> P03[PIX-03 Recipient] --> P10[PIX-10 Amount] --> P12[PIX-12 Review]
  P12 -- "Enviar Pix" --> E((pix event))
  E -- allow --> P21[PIX-21 Sent] --> P30[PIX-30 Receipt]
  E -- step_up --> P22[PIX-22 Challenge] -- passed --> P21
  P22 -- "failed / expired" --> P24[PIX-24 Not sent]
  E -- deny --> P24
  E -- manual_review --> P25[PIX-25 Held]
  P25 -- released --> P21
  P25 -- "denied / expired" --> P24
```

---

## PIX-01 Pix hub (tab)
**Layout:** large title "Pix"; action grid: **Enviar** (working), Receber, Copia e Cola, Ler
QR code, Minhas chaves (showcase, "Em breve" pill); "Limites do Pix" row → SEC-20;
"Contatos recentes" horizontal list (synthetic). **States:** loading recents skeleton; no
recents ("Seus contatos aparecem aqui depois do primeiro Pix"); offline (Enviar disabled with
reason).

| Key | Draft pt-BR |
|---|---|
| `pix.hub.title` | Pix |
| `pix.hub.send` | Enviar |
| `pix.hub.receive` | Receber |
| `pix.hub.copy_paste` | Copia e Cola |
| `pix.hub.scan` | Ler QR code |
| `pix.hub.keys` | Minhas chaves |
| `pix.hub.limits` | Limites do Pix |
| `pix.hub.recents` | Contatos recentes |

## PIX-02 Key or contact
**Layout:** title "Para quem?"; `PixKeyInput` (auto-detects type, paste button); below, tabs
"Recentes" / "Contatos" (synthetic contacts only, never the phone's address book: Q-P5);
primary "Continuar" enabled when the key format is valid.
**States:** empty; typing; detected type chip; invalid format ("Confira a chave: um CPF tem 11
números"); looking up (skeleton RecipientCard, inline); not found ("Não encontramos essa
chave. Confira e tente de novo."); lookup error / offline.
**a11y:** detected type announced politely ("Chave de celular").

| Key | Draft pt-BR |
|---|---|
| `pix.key.title` | Para quem? |
| `pix.key.placeholder_label` | Chave Pix: CPF, celular, e-mail ou chave aleatória |
| `pix.key.detected` | Chave: {key_type} |
| `pix.key.paste` | Colar |
| `pix.key.invalid.cpf` | Confira a chave: um CPF tem 11 números. |
| `pix.key.not_found` | Não encontramos essa chave. Confira e tente de novo. |

## PIX-03 Recipient
**Purpose:** let the customer recognise who receives the money before typing an amount (a key
mistake or a scammer's key is caught here).
**Layout:** RecipientCard (initials, name as the DICT would show it, partially masked; CPF
masked "•••.123.456-••"; synthetic bank "Banco Exemplo 001"; key type + masked key); a
"Primeiro Pix para esta pessoa" pill when first time (neutral, informational); primary "Sim,
continuar"; tertiary "Não é essa pessoa".

| Key | Draft pt-BR |
|---|---|
| `pix.recipient.title` | É para essa pessoa? |
| `pix.recipient.first_time` | Primeiro Pix para esta pessoa |
| `pix.recipient.confirm` | Sim, continuar |
| `pix.recipient.not_them` | Não é essa pessoa |

## PIX-10 Amount
**Layout:** recipient chip at top ("Para João S."); `AmountInput` with cents-first pad;
"Saldo disponível R$ {balance}"; optional "Adicionar mensagem" (140 chars, free text but
never sent to any LLM); primary "Continuar"; "Agendar" (showcase, "Em breve").

### PIX-11 Inline notices under the amount
| Condition | Variant | Draft pt-BR | Key |
|---|---|---|---|
| Amount > available balance | danger (primary disabled) | Valor maior que seu saldo disponível. | `pix.amount.over_balance` |
| Amount > the customer's own Pix limit (SEC-20) | warning (primary disabled) | Acima do seu limite de Pix de {period}. Ajustar limite > | `pix.amount.over_limit` |
| New account, this Pix takes the 24 h total over R$ 3.000 | info (primary enabled) | Contas novas: Pix acima de R$ 3.000 em 24 h passam por uma análise de até 30 minutos. | `pix.amount.new_account_review` |
| Amount ≥ R$ 1.000 (high value, policy) | none by default | We do not pre-announce the extra check (Q-P1) | — |

The new-account notice is shown **before** sending so the hold is never a surprise. Whether
to show it depends on Q-P1 (default: show).

| Key | Draft pt-BR |
|---|---|
| `pix.amount.title` | Quanto você quer enviar? |
| `pix.amount.available` | Saldo disponível {balance} |
| `pix.amount.message` | Adicionar mensagem |
| `pix.amount.schedule` | Agendar |

## PIX-12 Review
```
 ✕                                   
 Revise o Pix
 ┌──────────────────────────────┐
 │ R$ 1.250,00          Alterar │  <- amountL
 │ Para    João Silva           │
 │ CPF     •••.123.456-••       │
 │ Banco   Banco Exemplo 001    │
 │ Chave   Celular (11) •••-9876│
 │ Quando  Agora                │
 │ Tarifa  Grátis               │
 └──────────────────────────────┘
 Mensagem: "almoço"
 🛡 Antes de enviar: a Orla nunca pede
    para você fazer um Pix "de teste" ou
    "para proteger sua conta".            <- anti-scam line, InfoCard, neutral
 [          Enviar Pix          ]
```
**Event:** "Enviar Pix" → `pix` decision. Haptic `confirm`. Button loading; after 1 s
`DecisionProgress`. The screen stays until the outcome is known; the customer cannot double
send (button disabled, same idempotency key).
**States:** deciding; network error before an answer ("Não sabemos se o Pix foi enviado"
must never appear: the app re-queries the same idempotency key and shows the real outcome; if
still unknown after 30 s: "Ainda estamos confirmando. Seu Pix não será enviado duas vezes."
and the status moves to the statement as "Confirmando"); offline (button disabled).
**Back while deciding (ADR-0052 5.7b, Q8):** while the send is in flight or has no answer,
the iOS swipe is off and Android back does nothing; "Tentar de novo" resends the same key.
**Close while deciding (PM, QA 5.7b m1):** "✕" stays enabled, also while the send is in
flight; it goes Home and cancels nothing. A late answer navigates nowhere; making the same Pix
again joins or resumes that send under the same key.
**Replacing an unanswered send (Q11):** if the person comes back from PIX-10 with a
*different* recipient or amount while an earlier send still has no answer, a dialog asks
first: `pix.pending.replace.title` / `.body`; "Fazer o novo Pix" (`.confirm`) opens PIX-12 for
the new Pix (the pending send is replaced once the new one is sent), "Conferir o Pix anterior"
(`.cancel`) opens the statement. The same recipient and amount resume the pending send without a dialog.

| Key | Draft pt-BR |
|---|---|
| `pix.review.title` | Revise o Pix |
| `pix.review.edit` | Alterar |
| `pix.review.scam_note` | A Orla nunca pede para você fazer um Pix "de teste" ou "para proteger sua conta". |
| `pix.review.cta` | Enviar Pix |
| `pix.review.still_confirming` | Ainda estamos confirmando. Seu Pix não será enviado duas vezes. |
| `pix.pending.replace.title` | Começar um novo Pix? |
| `pix.pending.replace.body` | Ainda não temos a resposta do Pix anterior, e ele pode já ter sido enviado. Confira seu extrato antes de fazer outro. |
| `pix.pending.replace.confirm` | Fazer o novo Pix |
| `pix.pending.replace.cancel` | Conferir o Pix anterior |

## PIX-21 Sent
Check draws once (480 ms; static with reduced motion), `success` haptic, "Pix enviado",
amount, recipient, time; actions: primary "Ver comprovante" (PIX-30), secondary "Fazer outro
Pix", tertiary "Voltar ao início". Variant **released after review**: line "Liberado depois
da análise, às {time}." No back gesture (close goes Home).

| Key | Draft pt-BR |
|---|---|
| `pix.sent.title` | Pix enviado |
| `pix.sent.released_note` | Liberado depois da análise, às {time}. |
| `pix.sent.receipt` | Ver comprovante |

## PIX-22 Step-up
Challenge screens from [challenges.md](challenges.md), with the Pix context strip on top
("Pix de R$ 1.250,00 para João S.") so the customer always knows what they confirm. Why
sentence by category (README). Typical: `common.why.high_value`, `common.why.new_device`,
`common.why.new_place`, `common.why.recent_change` (SIM). The floor alone: `common.why.security_floor`. Cancel → CHL-23 → back to PIX-12,
nothing sent.

| Key | Draft pt-BR |
|---|---|
| `pix.challenge.context` | Pix de {amount} para {name} |
| `pix.challenge.title` | Confirme que é você para enviar |

## PIX-23 Two steps (conditional)
Only if Q-P3 is approved: stepper "1 de 2" code, then "2 de 2" face, same shell (CHL-06).

## PIX-24 Not sent (deny)
Built on CHL-20. Always: "Seu dinheiro continua na sua conta." Variants:

| Variant | Cause | Title | Body | Next steps |
|---|---|---|---|---|
| A | Deny by score (or a floor with other reasons) | Não conseguimos enviar este Pix | Por segurança, ele não foi feito. Seu dinheiro continua na sua conta. | Falar com a gente; "Não fui eu" (SEC-30); Voltar ao início |
| B | High-value Pix with signals unavailable (protection mode), or the bank could not reach the orchestrator (ADR-0052 q1) | Não conseguimos enviar agora | Estamos com uma checagem a mais por precaução. Tente de novo em alguns minutos. | Tentar de novo (new decision); Voltar |
| C | Challenge failed / expired, or review verdict denied | Este Pix não foi enviado | Não foi possível confirmar a operação. O valor continua no seu saldo. | Tentar de novo; Falar com a gente |
| D | Held Pix expired (`PIX_REVIEW_EXPIRED`) | O tempo da análise acabou | Por segurança, o Pix não foi enviado. O valor voltou para o seu saldo e você pode tentar de novo. | Tentar de novo; Falar com a gente |
| Floor | Deny whose only reason is the security floor (`why_category = security_floor`, ADR-0052 5.7b Q9) | Não conseguimos concluir este Pix | Por segurança, este Pix não foi feito. Seu dinheiro continua na sua conta. Se você precisa fazer este Pix, fale com a gente. | Falar com a gente; Voltar ao início (no "Tentar de novo", no "Não fui eu"; no separate money-safe line, the body says it; calm: no red, no haptic) |

No reason codes, no "fraude". `error` haptic once (none for B: it is not the customer's fault
and not an alarm). Variant A offers "Precisa de ajuda agora?" chat.

| Key | Draft pt-BR |
|---|---|
| `pix.denied.a.title` | Não conseguimos enviar este Pix |
| `pix.denied.b.title` | Não conseguimos enviar agora |
| `pix.denied.b.body` | Estamos com uma checagem a mais por precaução. Tente de novo em alguns minutos. |
| `pix.denied.c.title` | Este Pix não foi enviado |
| `pix.denied.d.title` | O tempo da análise acabou |
| `pix.denied.d.body` | Por segurança, o Pix não foi enviado. O valor voltou para o seu saldo e você pode tentar de novo. |
| `pix.denied.floor.title` | Não conseguimos concluir este Pix |
| `pix.denied.floor.body` | Por segurança, este Pix não foi feito. Seu dinheiro continua na sua conta. Se você precisa fazer este Pix, fale com a gente. |
| `pix.denied.money_safe` | Seu dinheiro continua na sua conta. |

## PIX-25 Held for review (with deadline)
**Purpose:** the Pix is on hold; the customer sees status and **the time it ends**, not a
vague "em breve". Deadline from the decision (`review_deadline`): 30 min by day, 60 min at night
(ADR-0034). Status read from the review endpoint (`pending`, `released`, `denied`,
`expired`).

```
 ✕
 (shield-clock icon, warning)
 Seu Pix está em análise
 Contas novas têm uma análise rápida para Pix
 acima de R$ 3.000 em 24 horas.             <- why (common.why.new_account) 
 ┌──────────────────────────────────────┐
 │ Resposta até 14:52                    │  <- title3, warning; absolute time first
 │ ████████████░░░░░░  faltam 18 min     │  <- progress, muted; updates each minute
 └──────────────────────────────────────┘
  ● Pix recebido · 14:22
  ● Em análise
  ○ Resultado
 R$ 3.500,00 para Ana P. · reservado do seu saldo
 Avisamos por notificação quando terminar.
 [        Voltar ao início         ]
      Cancelar este Pix                       <- Q-P4
```
- **Absolute time first** ("até 14:52"), relative second ("faltam 18 min"): calmer than a
  countdown and readable by screen readers. The relative line updates every minute; the
  screen reader is told only at 10 and 5 minutes left and at the result.
- **Money:** "reservado do seu saldo" (Q-P2 default): the amount leaves the available
  balance while pending and returns at once if not sent.
- **Status refresh:** poll the review status every 30 s while open, on app foreground and on
  push. The first read past the deadline returns `expired` (ADR-0034 E).
- **Results:** `released` → PIX-21 with released note + `success` haptic; `denied` → PIX-24 C;
  `expired` → PIX-24 D. Push notification for each.
- **Night variant:** "Resposta até 23:40" (60 min). No special copy needed.
- **`NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE` variant:** why = `protection_mode`.
- **Offline:** last known status + "Sem conexão. A análise continua e avisamos quando
  terminar."

| Key | Draft pt-BR |
|---|---|
| `pix.held.title` | Seu Pix está em análise |
| `pix.held.deadline` | Resposta até {deadline_time} |
| `pix.held.remaining` | Faltam {minutes} min |
| `pix.held.step.received` | Pix recebido · {time} |
| `pix.held.step.reviewing` | Em análise |
| `pix.held.step.result` | Resultado |
| `pix.held.reserved` | {amount} para {name} · reservado do seu saldo |
| `pix.held.notify` | Avisamos por notificação quando terminar. |
| `pix.held.cancel` | Cancelar este Pix |
| `pix.held.offline` | Sem conexão. A análise continua e avisamos quando terminar. |
| `pix.held.released_note` | Liberado depois da análise. (PIX-21 when the bank sends no release time) |

## PIX-30 Receipt
SummaryCard + ID da transação (mono, copy), Data e hora, Autenticação (synthetic). **Diagonal
watermark "SIMULADO"** across the card (synthetic tokens, 8% opacity) and the footer line
`pix.receipt.synthetic_note` = "Comprovante simulado. Não vale como pagamento real." Both are
burned into the shared image, so a screenshot can never pass as a real receipt. Actions:
"Compartilhar" (native share sheet, image), "Salvar". a11y: receipt is one scroll view, each
row label/value pairs.

## Accessibility notes
- Amount and recipient are announced together on PIX-12 ("Enviar mil duzentos e cinquenta
  reais para João Silva").
- The held screen has no time limit for the customer; the deadline is the bank's.
- Contact avatars are initials, never photos.
