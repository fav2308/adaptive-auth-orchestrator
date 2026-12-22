# Home

**Status:** Draft for PM review · **Kind:** Working
**Entry points:** after login/unlock; "Início" tab; close on any final screen.
**Orchestrator events:** none (reads only). **Signals collected:** `behavior.touch`,
`session.flow` (kept in memory, sent with the next event). Pull-to-refresh is a read.

## HOME-01 Home

```
 ┌───────────────────────────────────────┐
 │ (MS) Olá, Marina   [SIMULADO]   🔔  👁 │  <- header: avatar initials, greeting, pill, inbox (showcase), hide balance
 │ ┌───────────────────────────────────┐ │
 │ │ SALDO EM CONTA                    │ │  <- BalanceCard (hero gradient)
 │ │ R$ 4.320,18                       │ │
 │ │ Ver extrato >                     │ │
 │ └───────────────────────────────────┘ │
 │  (Pix)  (Pagar) (Empréstimo) (Cartão) │  <- quick actions: 4 round 56 pt buttons + label
 │ ┌ status card (only when relevant) ─┐ │  <- held Pix / onboarding review / limited session
 │ └───────────────────────────────────┘ │
 │ ┌ ProtectedCard ────────────────────┐ │
 │ │ 🛡 Sua conta está protegida        │ │
 │ │ Celular de confiança, rosto        │ │
 │ │ cadastrado e localização ativos.  │ │
 │ │ Ver o que protegemos >            │ │
 │ └───────────────────────────────────┘ │
 │ Atividade recente          Ver tudo > │
 │ ↗ Pix para João S.     - R$ 120,00    │
 │ ↙ Pix de Ana P.        + R$ 300,00    │
 │ Produtos                               │
 │ [Cartões] [Investir] [Seguros] [Crédito]│  <- ProductTile grid, showcase marked "Em breve"
 └───────────────────────────────────────┘
   Início    Pix    Segurança    Você        <- TabBar
```

**Hierarchy:** balance → act (quick actions) → anything that needs attention (status card) →
reassurance (ProtectedCard) → history → discovery (products). The status card sits **above**
the ProtectedCard because a held Pix is time-bound.

### Regions and components
| Region | Component | Notes |
|---|---|---|
| Header | Avatar, greeting, `StatusPill` SIMULADO, `Button.icon` inbox and eye | The demo panel opens with a 2 s long-press on the Buckyou mark that appears in the pull-to-refresh header, or from "Você > Sobre" (demo-panel.md, Q-D1). The header itself has no hidden gesture. |
| Balance | `BalanceCard` | Hide state persisted on the phone; a11y "Saldo: quatro mil trezentos e vinte reais e dezoito centavos" or "Saldo oculto" |
| Quick actions | 4 `Button.icon` with labels | Pix → PIX-01; Pagar → showcase boletos; Empréstimo → CRD-01; Cartão → showcase card |
| Status card | `Banner` warning/info | Variants below |
| Protected | `ProtectedCard` | → SEC-40 |
| Activity | `ListItem.transaction` x 5 | → HOME-03 detail; "Ver tudo" → HOME-02 |
| Products | `ProductTile` grid | Showcase tiles have an "Em breve" pill |

### States
| State | What the customer sees |
|---|---|
| Loading | Skeleton of balance, 4 action circles, 3 rows; header is real at once |
| Balance error | Balance area: "Não conseguimos mostrar seu saldo agora" + "Tentar de novo"; rest of Home works |
| Activity empty (new account) | "Seus Pix e pagamentos aparecem aqui." + "Fazer um Pix" |
| Offline | `common.offline.banner` top; cached balance with "Atualizado às {time}"; quick actions that move money disabled with "Precisa de conexão" |
| Balance hidden | Amounts in Home and activity show "R$ ••••" |
| Held Pix | Status card warning: "Pix de R$ {amount} para {name} em análise · até {deadline_time}" → PIX-25 |
| Held Pix released/denied | Card turns ok ("Pix enviado") or neutral ("Pix não enviado. O valor continua no seu saldo.", Q-P2) for 24 h |
| New account (≤ 30 days) | Info card once, dismissable: first-days rule (Q-P1) |
| Onboarding in review | Info card: "Cadastro em análise"; Pix/Empréstimo disabled with the reason |
| Limited session (phone not bound) | Info card: "Este celular ainda não é de confiança" + "Confiar agora" (LOG-14) |
| Demo scenario active | A demo-styled chip under the header: "DEMO · Viagem para Recife" (demo tokens, mono). Tapping opens DEMO-01 |

### ProtectedCard states
| State | Condition | Title | Line |
|---|---|---|---|
| Protegida | Bound phone, face enrolled, location on | Sua conta está protegida | Celular de confiança, rosto cadastrado e localização ativos. |
| Proteção básica | Location or rhythm off | Proteção básica ativa | Ative a localização para pedirmos menos confirmações. |
| Atenção | New trusted device or SIM change in last 7 days (if exposed, Q-S3) | Mudança recente na sua conta | Foi você que trocou de celular? Se não, avise a gente. |

Never red: even "Atenção" uses warning, with a "Não fui eu" action to SEC-30.

| Key | Draft pt-BR |
|---|---|
| `home.header.greeting` | Olá, {first_name} |
| `home.balance.label` | Saldo em conta |
| `home.balance.statement` | Ver extrato |
| `home.balance.hidden` | Saldo oculto |
| `home.balance.error` | Não conseguimos mostrar seu saldo agora |
| `home.balance.updated_at` | Atualizado às {time} |
| `home.actions.pix` | Pix |
| `home.actions.pay` | Pagar |
| `home.actions.loan` | Empréstimo |
| `home.actions.card` | Cartão |
| `home.protected.title.ok` | Sua conta está protegida |
| `home.protected.body.ok` | Celular de confiança, rosto cadastrado e localização ativos. |
| `home.protected.title.basic` | Proteção básica ativa |
| `home.protected.body.basic` | Ative a localização para pedirmos menos confirmações. |
| `home.protected.title.attention` | Mudança recente na sua conta |
| `home.protected.link` | Ver o que protegemos |
| `home.held.card` | Pix de {amount} para {name} em análise, até {deadline_time} |
| `home.activity.title` | Atividade recente |
| `home.activity.empty` | Seus Pix e pagamentos aparecem aqui. |
| `home.products.title` | Produtos |
| `home.limited.banner` | Este celular ainda não é de confiança. |

## HOME-02 Statement (extrato)
List grouped by day (sticky day headers "Hoje", "Ontem", "18 de dezembro"), filter chips
(Tudo, Entradas, Saídas, Em análise), search. Each row: icon direction + label (never only
colour), name, time, amount, status pill when not plain done ("Em análise", "Não enviado").
States: loading skeleton, empty per filter, error, offline cached.

## HOME-03 Transaction detail
SummaryCard (Tipo, Para/De, Chave masked, Valor, Data e hora, Status, ID da transação in mono
with copy), actions: "Compartilhar comprovante" (PIX-30), "Fazer de novo", "Não reconheço este
Pix" → SEC-30. Held Pix detail opens PIX-25.

## Accessibility notes
- Quick actions are 56 pt circles inside 72 pt-wide tappable columns with the label inside the
  target.
- With font scale ≥ 1.6 the quick actions become a 2 x 2 grid and product tiles a single
  column.
- The hide-balance toggle: `accessibilityRole="switch"`, label "Ocultar saldo".
