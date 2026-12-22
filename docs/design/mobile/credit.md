# Credit request (personal loan)

**Status:** Draft for PM review, aligned with ADR-0052 · **Kind:** Working
**Entry points:** Home quick action "Empréstimo"; Home "Produtos > Crédito"; Você > Produtos.
**Orchestrator event:** one `credit_request` decision (consumer `bank-app`, through the bank
backend) when the customer taps "Contratar" on CRD-05. If the bank cannot reach the
orchestrator, nothing is contracted: CRD-09 variant "Tente de novo em alguns minutos". The simulation screens are local or reads. Idempotency key generated when CRD-05
opens.

**Scope note.** The orchestrator decides **authentication** (allow, step-up, review). Whether
the bank lends the money (underwriting) is simulated and outside it: by default every offer
shown is pre-approved up to a SYNTHETIC limit (Q-C2). All rates and amounts are SYNTHETIC.

## Outcomes

| Decision | Screen |
|---|---|
| `allow` | CRD-07 Money in your account |
| `step_up` (substantial / high) | CRD-06 → challenges.md → CRD-07 |
| `manual_review` (top band, degraded, no face, challenge failed: fail-safe for credit, ADR-0008) | CRD-08 Under review (no deadline, ADR-0034) |
| `deny` (security floor block) | CRD-09 Not completed |

## Signals collected

| Screen | Signals |
|---|---|
| CRD-02 simulation | `touch.*`. The credit amount is **not** a `typing.field` in `app-signals-v1` (only `password`, `pix_amount`; Q-C5) |
| CRD-05 review | `touch.*` |
| With the event | `app_signals` (`touch.*`, `geo.*`, `network.*`, `device.*`, `source`/`scenario`); facts from the bank: amount, installments |

## Flow

```mermaid
flowchart LR
  C01[CRD-01 Offer] --> C02[CRD-02 Simulate] --> C03[CRD-03 Result] --> C04[CRD-04 Purpose]
  C04 --> C05[CRD-05 Review terms] -- Contratar --> E((credit_request))
  E -- allow --> C07[CRD-07 Done]
  E -- step_up --> C06[CRD-06 Challenge] --> C07
  C06 -- "failed / expired" --> C08
  E -- manual_review --> C08[CRD-08 Under review]
  E -- deny --> C09[CRD-09 Not completed]
```

---

## CRD-01 Offer
**Layout:** title; hero amount "Até R$ {limit}" (amountL); 3 facts (taxa a partir de
{rate} ao mês, até 24 parcelas, dinheiro na conta na hora); SIMULADO pill next to the rate;
primary "Simular empréstimo". **States:** loading; no offer ("Ainda não temos uma oferta para
você. Tente de novo daqui a alguns dias." + Voltar); account in review (disabled with
reason); offline.

| Key | Draft pt-BR |
|---|---|
| `credit.offer.title` | Empréstimo pessoal |
| `credit.offer.limit` | Até {limit} |
| `credit.offer.rate` | Taxa a partir de {rate} ao mês |
| `credit.offer.cta` | Simular empréstimo |
| `credit.offer.none` | Ainda não temos uma oferta para você. |

## CRD-02 Simulate
**Layout:** "Quanto você precisa?" `AmountInput` (system numeric keyboard here, plus a
slider from R$ 500 to the limit in R$ 100 steps; the slider has `accessibilityActions`
increment/decrement and the field is always the accessible path); installments as chips
(6, 12, 18, 24); first due date picker (in 30 to 60 days). Result updates live (debounced 300
ms) in a sticky footer: "12x de R$ {installment}" + "Ver detalhes".
**States:** below minimum / above limit inline messages; calculating (footer skeleton).

| Key | Draft pt-BR |
|---|---|
| `credit.sim.title` | Quanto você precisa? |
| `credit.sim.installments` | Em quantas parcelas? |
| `credit.sim.first_due` | Primeira parcela em |
| `credit.sim.footer` | {n}x de {installment} |
| `credit.sim.over_limit` | O valor máximo para você é {limit}. |

## CRD-03 Result
SummaryCard: Valor recebido, Parcelas, Valor da parcela, Taxa de juros (a.m. and a.a.), IOF
(synthetic), **CET** (custo efetivo total, a.m. and a.a., required by Brazilian rules to be
prominent), Total a pagar. Primary "Continuar"; tertiary "Alterar".

| Key | Draft pt-BR |
|---|---|
| `credit.result.title` | Seu empréstimo |
| `credit.result.cet` | Custo efetivo total (CET) |
| `credit.result.total` | Total a pagar |

## CRD-04 Purpose (optional)
Chips: Organizar as contas, Reforma, Saúde, Estudos, Viagem, Outro; "Pular". Does not change
the decision today (no rule uses it); kept because benchmark apps ask it and it helps the
analyst read a review case. If the PM prefers fewer steps, remove (Q-C4).

## CRD-05 Review terms
**Layout:** summary (compact), "Resumo do contrato" expandable sections (plain-language bullets:
when installments are charged, what happens if late, how to cancel within 7 days), checkbox
"Li e concordo com o contrato" (required), primary "Contratar".
**Event:** "Contratar" → `credit_request` (haptic `confirm`, `DecisionProgress` after 1 s).
**States:** deciding; error before answer (re-query same idempotency key, never double
contract); offline (disabled).

| Key | Draft pt-BR |
|---|---|
| `credit.review.title` | Revise e contrate |
| `credit.review.contract_summary` | Resumo do contrato |
| `credit.review.accept` | Li e concordo com o contrato |
| `credit.review.cta` | Contratar |

## CRD-06 Challenge
challenges.md with a context strip "Empréstimo de R$ {amount} em {n}x". Why examples:
`common.why.new_device`, `common.why.protection_mode`. On a definitive failure or expiry the
fail-safe for credit is review → CRD-08 (not a deny).

| Key | Draft pt-BR |
|---|---|
| `credit.challenge.context` | Empréstimo de {amount} em {n}x |

## CRD-07 Money in your account
Check (480 ms once), "Dinheiro na conta", amount, "Primeira parcela em {date}", primary
"Ver saldo", secondary "Ver contrato" (PDF-like screen, SIMULADO watermark). `success` haptic.

| Key | Draft pt-BR |
|---|---|
| `credit.done.title` | Dinheiro na conta |
| `credit.done.first_due` | Primeira parcela em {date} |

## CRD-08 Under review
**Layout:** shield-clock icon (warning), "Seu pedido está em análise", why sentence
(category), "O que acontece agora" timeline (Pedido recebido → Análise → Resposta), "Nada é
cobrado até a aprovação.", expected time line **only if** the PM sets a service level (Q-C1;
default: "Em geral respondemos em até 1 dia útil."), primary "Voltar ao início". Home shows a
status card while pending; push on result.
**Results:** approved → CRD-07 (with "aprovado depois da análise"); not approved → CRD-09.

| Key | Draft pt-BR |
|---|---|
| `credit.review.pending.title` | Seu pedido está em análise |
| `credit.review.pending.nothing_charged` | Nada é cobrado até a aprovação. |
| `credit.review.pending.eta` | Em geral respondemos em até 1 dia útil. |

## CRD-09 Not completed
CHL-20 variant: "Não conseguimos concluir seu pedido", "Nada foi contratado e nada será
cobrado.", next steps (try later, chat, "Não fui eu"). Never "crédito negado por risco".

| Key | Draft pt-BR |
|---|---|
| `credit.denied.title` | Não conseguimos concluir seu pedido |
| `credit.denied.body` | Nada foi contratado e nada será cobrado. |
