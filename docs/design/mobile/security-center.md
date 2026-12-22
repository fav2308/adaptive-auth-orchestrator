# Security center ("Segurança" tab)

**Status:** Draft for PM review, aligned with ADR-0052 · **Kind:** Working
**Entry points:** "Segurança" tab; Home ProtectedCard; "Não fui eu" links on deny screens,
transaction details and recent logins; security push notifications.
**Orchestrator events:** `profile_change` for removing or binding a device, raising a Pix
limit, changing the password and re-enabling codes (Q-S1). Policy-v4 asks face 1:1 on every
profile change (ADR-0027). Reads for everything else.
**Signals:** `app_signals` (`touch.*`, `geo.*`, `network.*`, `device.*`) on each
`profile_change`; none on reads.

**Why a tab.** Security is a product feature at Buckyou: one tap from anywhere, readable by
anyone, and honest about what the phone sends.

## SEC-01 Hub

```
 Segurança
 ┌───────────────────────────────────────┐
 │ 🛡 Sua conta está protegida            │  <- same states as Home ProtectedCard
 │ 3 de 4 proteções ativas  Ver >        │
 └───────────────────────────────────────┘
 [ ⚠ Não fui eu / Relatar golpe        > ]  <- always visible, danger icon, neutral surface
 SEU ACESSO
  Celulares de confiança            1   >
  Acessos recentes                      >
  Senha e biometria                     >
  Códigos por SMS e WhatsApp   Ativos   >
 SEU DINHEIRO
  Limites do Pix                        >
 SEUS DADOS
  O que lemos do seu celular            >
  Privacidade e seus direitos (LGPD)    >   <- showcase detail, "Em breve" on actions
```

| Key | Draft pt-BR |
|---|---|
| `sec.hub.title` | Segurança |
| `sec.hub.score` | {n} de 4 proteções ativas |
| `sec.hub.report` | Não fui eu / Relatar golpe |
| `sec.hub.section.access` | Seu acesso |
| `sec.hub.devices` | Celulares de confiança |
| `sec.hub.logins` | Acessos recentes |
| `sec.hub.password` | Senha e biometria |
| `sec.hub.codes` | Códigos por SMS e WhatsApp |
| `sec.hub.codes.active` | Ativos |
| `sec.hub.codes.paused` | Pausados |
| `sec.hub.section.money` | Seu dinheiro |
| `sec.hub.limits` | Limites do Pix |
| `sec.hub.section.data` | Seus dados |
| `sec.hub.signals` | O que lemos do seu celular |
| `sec.hub.privacy` | Privacidade e seus direitos |

"4 proteções": trusted phone, face enrolled, location, typing rhythm. Never a numeric "risk".

## SEC-10 Trusted phones
**Layout:** up to **2 trusted phones** (ADR-0052 q3), each a card: label from `device.platform`
+ OS major ("iPhone · iOS 18", no model name is collected), "Este celular" tag on the current
one, "Confiável desde {date}", "Último acesso {relative}"; "Celulares anteriores" list (label,
period, "Não é mais de confiança"); footnote "Você pode ter até 2 celulares de confiança".
**Actions:** on the **other** trusted phone: "Deixar de confiar" (destructive, dialog) →
`profile_change` → face → that install loses its binding and its session. On this phone: "Sair
e desvincular este celular" (same event; then the app returns to ONB-01/LOG-10, since an unbound
install has no session). Previous phones: history only.
**States:** loading, error, offline (cached list, actions disabled).

| Key | Draft pt-BR |
|---|---|
| `sec.devices.title` | Celulares de confiança |
| `sec.devices.this` | Este celular |
| `sec.devices.since` | Confiável desde {date} |
| `sec.devices.previous` | Celulares anteriores |
| `sec.devices.untrust` | Deixar de confiar neste celular |

## SEC-15 Recent logins
**Purpose:** let the customer spot an access that was not theirs.
**Layout:** list of the last 30 days: icon + "Entrada" / "Entrada confirmada com rosto" /
"Tentativa não autorizada", device label (platform + OS), **approximate region** (never
coordinates, never network names), relative time. The phone never sends a city (ADR-0052 §2);
the region name, if any, is derived by the bank backend from the 0.1° cell with an offline
table (Q-S5); without it the row shows "Região aproximada indisponível". Row → detail sheet with the same + "Não fui eu" (→ SEC-30, prefilled).
**Data:** login decisions of this subject, customer-safe projection (outcome, factor family,
region, device label, time). Needs an API in the bank backend (Q-S2).
**States:** loading skeleton; empty ("Nenhum acesso nos últimos 30 dias além deste");
location not allowed on that access → "Região não disponível"; error; offline cached.

| Key | Draft pt-BR |
|---|---|
| `sec.logins.title` | Acessos recentes |
| `sec.logins.row.ok` | Entrada |
| `sec.logins.row.confirmed` | Entrada confirmada com {factor} |
| `sec.logins.row.blocked` | Tentativa não autorizada |
| `sec.logins.no_region` | Região não disponível |
| `sec.logins.not_me` | Não fui eu |

## SEC-20 Pix limits
**Layout:** two cards: **Durante o dia (6h às 20h)** and **À noite (20h às 6h)**, each with
"por Pix" and "por dia" values and an "Ajustar" button. Below, an info card about new accounts
(first 30 days review rule, Q-P1) and the high-value note (none by default).
**Adjust:** a sheet with an AmountInput and a slider.
- Lowering: immediate, no step-up (safer direction).
- Raising: `profile_change` → face → **effective after a waiting period** (default 24 h, as
  Brazilian banks do for Pix limit increases; Q-S1). The card shows "Novo limite vale a partir
  de {datetime}" with a "Cancelar aumento" link.
**States:** loading, error, offline (read-only).

| Key | Draft pt-BR |
|---|---|
| `sec.limits.title` | Limites do Pix |
| `sec.limits.day` | Durante o dia (6h às 20h) |
| `sec.limits.night` | À noite (20h às 6h) |
| `sec.limits.per_pix` | Por Pix |
| `sec.limits.per_day` | Por dia |
| `sec.limits.adjust` | Ajustar |
| `sec.limits.pending_raise` | Novo limite vale a partir de {datetime} |
| `sec.limits.cancel_raise` | Cancelar aumento |

## SEC-25 Codes by SMS and WhatsApp
Shows "Ativos" or "Pausados". Paused (ADR-0027, after a failed face on a profile change):
explanation "Pausamos os códigos depois de uma confirmação pelo rosto que não deu certo. Eles
voltam quando você confirmar pelo rosto." + primary "Confirmar pelo rosto" (→ CHL-03; a pass
restores codes, `OTP_RESTORED_BY_FACE`) + "Falar com a gente" (an analyst can restore after a
manual analysis). Event for "Confirmar pelo rosto": Q-S1.

| Key | Draft pt-BR |
|---|---|
| `sec.codes.paused.body` | Pausamos os códigos depois de uma confirmação pelo rosto que não deu certo. Eles voltam quando você confirmar pelo rosto. |
| `sec.codes.paused.cta` | Confirmar pelo rosto |

## SEC-30 "Não fui eu" / report a scam
**Purpose:** the fastest path to safety. Reachable logged out (from LOG-04) in a reduced form.
**Step 1, what happened** (radio list): "Não reconheço um Pix", "Não reconheço um acesso",
"Perdi meu celular ou fui roubado", "Fiz um Pix para um golpista", "Outra coisa".
**Step 2, protect now** (based on the answer):
- **Bloquear acesso agora** (destructive, for lost phone / unknown access): signs out every
  phone and pauses Pix out until the customer confirms with the face on a trusted phone (Q-S4).
- **Contestar o Pix** (for unknown Pix or scam): opens a simulated dispute with a protocol
  number (SYNTHETIC), says the bank will contact the receiver's bank (Brazil's special refund
  mechanism exists; we do not promise money back), status in Home.
- **Falar com a gente** (chat, showcase).
**Step 3, done:** protocol, what happens next, "Seu dinheiro" status. `warning` haptic on the
block, none elsewhere.
**Copy rules:** never "você caiu num golpe" as blame; "Golpes acontecem com qualquer pessoa.
Vamos agir agora."

| Key | Draft pt-BR |
|---|---|
| `sec.report.title` | O que aconteceu? |
| `sec.report.opt.unknown_pix` | Não reconheço um Pix |
| `sec.report.opt.unknown_login` | Não reconheço um acesso |
| `sec.report.opt.lost_phone` | Perdi meu celular ou fui roubado |
| `sec.report.opt.scam` | Fiz um Pix para um golpista |
| `sec.report.opt.other` | Outra coisa |
| `sec.report.reassure` | Golpes acontecem com qualquer pessoa. Vamos agir agora. |
| `sec.report.block` | Bloquear acesso agora |
| `sec.report.block.body` | Saímos da sua conta em todos os celulares e pausamos os Pix até você confirmar pelo rosto num celular de confiança. |
| `sec.report.dispute` | Contestar o Pix |
| `sec.report.dispute.body` | Vamos falar com o banco de quem recebeu. Não dá para garantir a devolução, mas agimos agora. |
| `sec.report.protocol` | Protocolo {protocol} |

## SEC-40 What we read from your phone
**Purpose:** the honest sensor page (LGPD transparency). One card per signal, same structure:

```
 ┌ 📍 Área aproximada ────────────────── [ on ] ┐
 │ O que lemos: sua localização, só com o app   │
 │ aberto.                                      │
 │ O que sai do celular: uma área de cerca de   │
 │ 5 km. Nunca o endereço nem a cidade.         │
 │ Para quê: reconhecer seus lugares de sempre  │
 │ e pedir menos confirmações.                  │
 │ Se desligar: pode pedir mais confirmações.   │
 └──────────────────────────────────────────────┘
```

| Signal | Control | Draft title |
|---|---|---|
| `device.*` + the install binding | none (required for the account) | O aparelho |
| `geo.geohash` (5 chars), `geo.permission` | switch (sends `null`) → OS settings if revoked there | Área aproximada |
| `network.kind`, `network.wifi_hash` | switch for the hash; on Android it also needs location; usually unavailable on iPhone | Rede Wi-Fi |
| `typing.*` (password, Pix amount), `touch.*` | in-app switch (sends `null`) | Ritmo de digitação e toque |
| SIM change (carrier) | none, read by the bank from the carrier, not from the phone | Troca de chip |

**"Ver o que foi enviado no último acesso"** (transparency panel, a Buckyou signature): a
sheet showing the exact `app_signals` of the last event, as the app built them, e.g. "Área:
7nqhr (cerca de 5 km) · Rede: Wi-Fi, código a3f9…e21 · Senha: 6 mudanças, ritmo médio 182 ms ·
Toques: 14 · Aparelho: Android 15, físico, sem root · Origem: celular". The app keeps a copy of
only the last payload, on the phone, to show here; the bank never stores it. Mono for
values. This turns "we only send derived signals" into something the customer can verify.

**"Como decidimos"** box: "Cada acesso e cada Pix passam por uma checagem automática em
menos de um segundo, sempre com as mesmas regras. Quando algo foge do seu padrão, pedimos uma
confirmação. Uma pessoa do nosso time só olha quando há uma análise, e nunca vê sua senha ou
sua foto."

| Key | Draft pt-BR |
|---|---|
| `sec.signals.title` | O que lemos do seu celular |
| `sec.signals.reads` | O que lemos |
| `sec.signals.leaves` | O que sai do celular |
| `sec.signals.purpose` | Para quê |
| `sec.signals.if_off` | Se desligar |
| `sec.signals.last_sent` | Ver o que foi enviado no último acesso |
| `sec.signals.how_we_decide.title` | Como decidimos |
| `sec.signals.how_we_decide.body` | Cada acesso e cada Pix passam por uma checagem automática em menos de um segundo, sempre com as mesmas regras. Quando algo foge do seu padrão, pedimos uma confirmação. |
| `sec.signals.sim.body` | A troca de chip não é lida do seu celular: consultamos a operadora antes de enviar um código. |

## SEC-45 Password and biometrics
Change password (→ `profile_change` → face → new PinPad x2); biometric unlock switch (local,
no event); "Usar biometria para confirmar Pix" switch (local convenience, Q-A5).

## Accessibility notes
- Each signal card is one group with the switch as its control; the switch label includes the
  signal name ("Área aproximada, ativado").
- The report flow has no time limit and can be completed with the screen reader in under 6
  focus stops per step.
