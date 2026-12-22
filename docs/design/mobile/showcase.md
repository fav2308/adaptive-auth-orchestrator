# Showcase screens (non-functional)

**Status:** Draft for PM review · **Kind:** Showcase

These screens make Buckyou feel like a whole bank. They are fully drawn with SYNTHETIC data,
use the same components and tokens, and trigger **no orchestrator event**. Every action that
would do something opens the `ComingSoon` sheet (components.md §11): title "Isso ainda está
chegando", body "Este produto é só uma vitrine neste app de demonstração.", button "Entendi".
Navigation inside a showcase screen (tabs, scrolling, expanding) works, so it does not feel
broken.

**Internal marking:** each screen's route is listed in `SHOWCASE_ROUTES` (mobile engineer)
and carries a small neutral "Em breve" pill on its primary action. No orchestrator call may
be wired from these routes (QA can check this list).

| Key (shared) | Draft pt-BR |
|---|---|
| `show.coming_soon.title` | Isso ainda está chegando |
| `show.coming_soon.body` | Este produto é só uma vitrine neste app de demonstração. |
| `show.coming_soon.ok` | Entendi |
| `show.pill` | Em breve |

---

## SHW-10 Cards (virtual card)
**Layout:** a card visual (cobalt with the ring motif, no network brand logo: a generic
"débito e crédito" label; number "•••• 4821"; SIMULADO micro-text on the card face), actions
row: "Ver dados" (sheet with a fully fake number in an obviously invalid test range, blurred
until tapped), "Bloquear", "Ajustes"; "Fatura" summary (synthetic amount, due date); "Limite"
bar. The **"Ver dados"** sheet would be a `profile_change`-like sensitive read in a real bank;
noted as a future orchestrator use case (Q-X1).

| Key | Draft pt-BR |
|---|---|
| `show.cards.title` | Cartões |
| `show.cards.virtual` | Cartão virtual |
| `show.cards.show_data` | Ver dados |
| `show.cards.block` | Bloquear |
| `show.cards.invoice` | Fatura atual |

## SHW-20 Investments
**Layout:** total invested (synthetic), "Rende mais que a poupança" product cards (CDB 100% CDI
liquidez diária, Tesouro, Fundos), each with rate, liquidity and minimum; a simple area chart
(decorative, a11y summary "Seu patrimônio subiu 1,2% no mês"). "Investir" → ComingSoon.

| Key | Draft pt-BR |
|---|---|
| `show.invest.title` | Investimentos |
| `show.invest.total` | Total investido |
| `show.invest.cta` | Investir |

## SHW-30 Insurance
Three product cards: Celular (pairs with the security story: "Proteção contra roubo e
golpes"), Vida, Pix protegido. Price per month (synthetic), "Contratar" → ComingSoon.

| Key | Draft pt-BR |
|---|---|
| `show.insurance.title` | Seguros |
| `show.insurance.phone` | Seguro celular |
| `show.insurance.pix` | Pix protegido |

## SHW-40 Payments (boletos)
"Pagar" hub: "Ler código de barras", "Colar código", upcoming bills list (synthetic), a
barcode-scan camera mock (no camera permission requested; the screen shows a static frame and
ComingSoon). Future orchestrator use case (Q-X1).

| Key | Draft pt-BR |
|---|---|
| `show.pay.title` | Pagar |
| `show.pay.scan` | Ler código de barras |
| `show.pay.paste` | Colar código |

## SHW-50 "Você" (profile and settings hub)
**Working parts:** theme (Sistema / Claro / Escuro, applied at once and stored on the phone),
language (Português / English), "Segurança" shortcut, "Sobre" (version, SIMULADO statement,
licences, demo entry by 7 taps). **Showcase parts:** personal data (read-only synthetic
persona with "Editar" → ComingSoon; a real edit would be `profile_change`), "Meus documentos",
"Indique e ganhe", "Ajuda".
Header: initials avatar, name, "Conta {agency}-{account}" (synthetic), SIMULADO pill.

| Key | Draft pt-BR |
|---|---|
| `show.you.title` | Você |
| `show.you.theme` | Aparência |
| `show.you.theme.system` | Igual ao celular |
| `show.you.theme.light` | Claro |
| `show.you.theme.dark` | Escuro |
| `show.you.language` | Idioma |
| `show.you.about` | Sobre |
| `show.you.about.synthetic` | Buckyou é um banco fictício, criado para demonstrar um orquestrador de autenticação. Nenhum dado, nome ou valor é real. |

## SHW-60 Inbox / notifications
Bell in the Home header. List of synthetic messages grouped "Novas" / "Anteriores": Pix
received, security ("Novo celular de confiança: {model}"), product news. **The security and
Pix-result items are working** when they come from real events (held Pix result, new device
bound), because the customer needs them; marketing items are static. Empty state "Tudo em
dia por aqui."

| Key | Draft pt-BR |
|---|---|
| `show.inbox.title` | Avisos |
| `show.inbox.empty` | Tudo em dia por aqui. |
| `show.inbox.new` | Novas |
| `show.inbox.earlier` | Anteriores |
