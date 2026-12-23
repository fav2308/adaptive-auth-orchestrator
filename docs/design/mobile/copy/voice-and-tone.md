# Orla: voice and tone

**Status:** Draft for PM review · **Owner:** copywriter · **Date:** 2026-12-22
**Applies to:** the Orla app (`mobile/`), customer side. The operator dashboard keeps its own
voice (precise, dense, domain terms). **Source of truth for strings:** `pt-BR.json` (reference)
and `en-US.json` in this folder; the mobile engineer turns them into `mobile/src/i18n/`.

Orla is a **fictitious** bank. Every name, CPF, key, balance and rate in the copy is SYNTHETIC,
and the app says so with the "SIMULADO" / "SIMULATED" marker.

---

## 1. Brand line (Q-B3)

**Decided by the PM on 2026-12-23: "Protege sem complicar." / "Protection without the hassle."**

| Option | pt-BR | en-US | Read |
|---|---|---|---|
| **A (chosen)** | **Protege sem complicar.** | **Protection without the hassle.** | Says the product promise (adaptive friction) in plain words. Verb first, no ambiguity. |
| B | Seguro sem drama. | Safe, without the drama. | The designer's draft. Charming, but in pt-BR "seguro" also means *insurance*, and Orla shows insurance products: on a store-like screen it can read as "insurance without drama". "Drama" can also sound flippant next to a real scam. |
| C | Calma por fora, atenta por dentro. | Calm on the outside, alert on the inside. | Best image of the brand (the shore, the spark), but long for a splash and it hints at watching the customer. |

**Choice: A.** It is the shortest honest description of what the orchestrator does for the
customer: protection that only asks for something when it is needed. Use it on the splash,
the welcome screen and store-like surfaces only (`common.brand.line`). Never on a step-up,
deny, held or error screen.

## 2. Who Orla is when it talks

Orla is the friend who is good with money and good with security. It is **warm, clear, calm
and never accusatory**. It talks to you, not at you.

| Trait | Sounds like | Never sounds like |
|---|---|---|
| Clear | "Confirme que é você para enviar." | "Autenticação adicional requerida para prosseguir." |
| Calm | "Por precaução, estamos fazendo uma checagem a mais." | "ALERTA: atividade incomum detectada!" |
| Respectful | "Não quer dizer que você fez algo errado." | "Identificamos atividade suspeita na sua conta." |
| Honest | "Só sai do celular uma área de cerca de 5 km." | "Usamos seus dados para melhorar sua experiência." |
| Warm | "Sua conta está pronta, Marina." | "Parabéns!!! Você arrasou!!!" |
| Brief | One idea per sentence, the action first. | Paragraphs on a screen with a button. |

## 3. Do and don't

**Do**
- Use "você". Short sentences. Put the action first ("Confirme pelo seu rosto", not "É
  necessário que seja realizada uma confirmação").
- Say **why** a check appears in one sentence (the `common.why.*` categories), **what** to
  do, and **what happens next**.
- On every stop, say **whether the money moved** (it did not), **what the person can do now**,
  and **how to reach help**.
- Say what the app reads, what leaves the phone and what for, in that order.
- Name the money: "Seu dinheiro continua na sua conta." beats "A operação não foi concluída."
- Use "a Orla" in pt-BR (feminine, with the article): "a Orla nunca pede códigos". In en-US,
  "Orla" without an article.
- Use sentence case everywhere. Uppercase only for the overline labels and the SIMULADO marker.

**Don't**
- Never show a reason code, a score, "risco", "risk", "score", "fraude detectada",
  "suspeito", "bloqueado por segurança" as the first words to a customer.
- Never name a provider, a bureau or a strong fraud signal (emulator, root, bureau flag). Those
  fall into `common.why.protection_mode`.
- Never blame: no "você errou", "você caiu num golpe", "operação irregular".
- Never promise what the product does not do: no "devolvemos seu dinheiro", no "100% seguro",
  no service level the PM has not set.
- No exclamation marks on security screens. At most one, on a success moment.
- No emoji in product copy.
- No real bank names, slogans or brand terms. Bank names in copy are SYNTHETIC ("Banco
  Exemplo 001").
- No countdown language in red ("Corra!", "Últimos segundos"). Time is stated, not pushed.

## 4. Glossary pt-BR ↔ en-US

| Concept (internal) | pt-BR (customer) | en-US (customer) | Notes |
|---|---|---|---|
| Pix | Pix | Pix | Never translated. Plural in pt-BR: "os Pix". In en-US, "Pix transfer(s)" when a noun phrase reads better. |
| Pix key | chave Pix | Pix key | Types: CPF, CNPJ, celular / phone, e-mail / email, chave aleatória / random key. |
| CPF | CPF fictício | synthetic CPF | Always "fictício"/"synthetic" when shown in this app. |
| step-up | confirmação ("confirme que é você") | confirmation ("confirm it’s you") | Never "step-up", "autenticação forte", "desafio" to the customer. |
| challenge | confirmação | confirmation | Same. |
| factor `transactional_password` | senha de 4 dígitos | 4-digit password | |
| factor `otp_sms` / `otp_whatsapp` | código por SMS / por WhatsApp | code by text message / by WhatsApp | "SMS" is fine in pt-BR; en-US says "text message". |
| factor `face_biometrics` | confirmação pelo rosto | face check | |
| factor `face_bureau` | selfie para confirmar sua identidade | selfie to confirm your identity | |
| native biometrics (local unlock) | {biometric_name} (Face ID, digital) | {biometric_name} (Face ID, fingerprint) | Local only; never called "biometria da Orla". |
| allow | (nothing shown) | (nothing shown) | Zero friction is silent. |
| deny | "não conseguimos concluir/enviar" | "we couldn’t complete/send" | Never "negado" / "denied" / "recusado" as a title. |
| `manual_review` | análise / em análise | review / under review | |
| held Pix | Pix em análise | Pix under review | |
| `review_deadline` | "resposta até {time}" | "answer by {time}" | Absolute time first. |
| reserved amount | reservado do seu saldo | set aside from your balance | |
| bound install / trusted device | celular de confiança | trusted phone | "vincular" / "link". |
| binding | vincular este celular | link this phone | |
| degraded / protection mode | checagem a mais por precaução | extra check as a precaution | Never "instabilidade no provedor". |
| orchestrator unavailable (503) | instabilidade do nosso lado | a problem on our side | Never "orquestrador". |
| `app_signals` | o que lemos do seu celular | what we read from your phone | |
| geohash | área aproximada (cerca de 5 km) | approximate area (about 5 km) | Never "cidade": no city name leaves the phone. |
| `wifi_hash` | código embaralhado da rede | scrambled network code | "Embaralhado" is our plain word for hash. |
| typing/touch cadence | ritmo de digitação e toque | typing and tapping rhythm | |
| SIM swap | troca de chip | SIM change | |
| report fraud | Não fui eu / Relatar golpe | It wasn’t me / Report a scam | |
| dispute (MED) | contestar o Pix | dispute the Pix | Never promise a refund. |
| showcase | em breve | coming soon | |
| synthetic marker | SIMULADO | SIMULATED | The dashboard uses SINTÉTICO / SYNTHETIC; the app uses the word a customer understands. |
| demo panel | painel de demonstração | demo panel | Tool voice, see §9. |

## 5. Writing friction (step-up)

Structure, always in this order:
1. **Title = the action** in "você" form: "Confirme que é você para enviar", "Vamos confirmar
   pelo seu rosto".
2. **Why** = one `common.why.*` sentence, chosen by the bank backend. Never a second reason.
3. **Factor area** with its own one-line instruction.
4. "Por que estou vendo isso?" opens the long explanation (`chal.why_sheet.*`), which always
   ends by saying it is not the customer's fault: "Não quer dizer que você fez algo errado."
5. Attempts left appear **only after** a wrong attempt (Q-H2), with ICU plurals.

The categories (six final, plus `security_floor` added on 2026-12-23):

| Key | pt-BR | en-US |
|---|---|---|
| `common.why.new_device` | É a primeira vez deste celular na sua conta. | It’s the first time we’ve seen this phone on your account. |
| `common.why.new_place` | Você está num lugar ou numa rede diferente do habitual. | You’re in a different place or on a different network than usual. |
| `common.why.high_value` | Operações de valor mais alto pedem uma confirmação a mais. | Higher-value transactions need one extra confirmation. |
| `common.why.recent_change` | Houve uma mudança recente na sua linha de celular ou no seu cadastro. | There was a recent change to your phone line or account details. |
| `common.why.new_account` | Nos primeiros 30 dias da conta, Pix que somam mais de R$ 3.000 em 24 horas passam por uma análise rápida. | In your account’s first 30 days, Pix transfers adding up to more than R$3,000 in 24 hours get a quick review. |
| `common.why.protection_mode` | Por precaução, estamos fazendo uma checagem a mais agora. | As a precaution, we’re adding an extra check right now. |
| `common.why.security_floor` | Esta é uma confirmação de rotina para este Pix. | This is a routine confirmation for this Pix. |

`security_floor` (ADR-0052 5.7, PM Q9) covers a step-up or deny caused only by the security
floor on an ordinary Pix. It is routine on purpose: it does not say "agora" or "por
precaução", so it does not suggest that a retry would go differently. The floor-only deny uses
`pix.denied.floor.*`, which points to help instead of "Tentar de novo". The PM asked
(2026-12-23) for wording that holds under any policy: "para este Pix", not "em todo Pix".

`high_value` was widened from "Pix de valor mais alto" to "Operações" so it also works on
credit. `new_account` states the actual rule instead of "um limite", because the rule is a
review, not a cap.

## 6. Writing a denial

Every deny screen answers three questions, in this order:
1. **What happened**, without blame: "Não conseguimos enviar este Pix."
2. **Where the money is**: "Seu dinheiro continua na sua conta." (always, on money flows).
3. **What you can do now**: retry later, use your usual phone, talk to us, "Não fui eu".

Rules: no reason, no "risco", no "fraude". "Por segurança" is allowed once, in the body,
never as the first words. When the stop is on our side (503, protection mode), say so: "É uma
instabilidade do nosso lado." and skip the error haptic. On Pix variant A, add the anti-scam
hint ("Se alguém pediu este Pix por ligação ou mensagem, pare e fale com a gente.").

## 7. Writing a held Pix

- Title states the status: "Seu Pix está em análise."
- Why: the category sentence.
- **Absolute time first** ("Resposta até 14:52"), relative second ("Faltam 18 min"). Never
  "em breve", never "aguarde".
- Say **where the money is**: "reservado do seu saldo" (Q-P2), and that it returns at once if
  the Pix is not sent.
- Say **how the person will know**: "Avisamos por notificação quando terminar."
- Offer the safe direction: "Cancelar este Pix" (Q-P4).
- The step label is "Pedido recebido", not "Pix recebido" (that reads as money received).

## 8. Writing permission and privacy texts (LGPD)

Every explainer has the same four parts, in this order, and the same labels everywhere:
**O que lemos** (what we read) · **O que sai do celular** (what leaves the phone) · **Para quê**
(what for) · **Se não permitir / Se desligar** (what changes if you say no).

- Our explainer always comes **before** the OS dialog, and "Agora não" is always there.
- Name the exact data: "uma área de cerca de 5 km", "um código embaralhado", "a contagem, a
  média e a variação dos intervalos". Never "dados de uso", "informações do dispositivo".
- Say what **never** leaves: address, city, network name, what you type, where you tap, photos,
  contacts, phone number.
- Say the consequence of "no" honestly, with "pode" (may), never as a threat: "pode pedir mais
  confirmações". For the rhythm signal, which today feeds only the shadow scorer, do not claim
  more confirmations: "O app continua funcionando normalmente."
- Cite the legal basis only where it helps trust (ONB-12: LGPD art. 11, II, g). Never invent a
  retention period or a right the product does not implement. The retention period is the
  PM's (2026-12-23): derived summaries are kept for up to 90 days without use, then deleted
  (`onb.privacy.retention`).

## 9. Demo panel voice

The panel is a **developer tool**, not Orla. Lowercase labels, mono, terse, technical terms
allowed (geohash, wifi_hash, install_id, shadow), scenario ids in English as in ADR-0052, no
"você", no warmth, no Orla brand line. Its header always says "DEMO · NÃO FAZ PARTE DO BANCO".

## 10. Errors

Every error says: **what happened** · **what you can do** · **whether your money is safe**.
- "Não conseguimos mostrar seu saldo agora." + "Tentar de novo".
- Uncertain outcome on a money action: never "Não sabemos se o Pix foi enviado". Say "Ainda
  estamos confirmando. Seu Pix não será enviado duas vezes."
- Offline: "Sem conexão." + what still works + what needs a connection.

## 11. Numbers, money, dates and times

Values are formatted by `Intl` for the active locale and passed into placeholders. Copy never
concatenates a currency symbol or a date.

| Kind | pt-BR | en-US | Rule |
|---|---|---|---|
| Money | R$ 1.234,56 | R$1,234.56 | `Intl.NumberFormat(locale, { style: 'currency', currency: 'BRL' })`. Always BRL, always the symbol. Amounts are `Decimal`/integer cents, never float. |
| Whole money in rule text | R$ 3.000 | R$3,000 | Written in each locale's form when the value is part of a fixed rule sentence. |
| Hidden money | R$ •••• | R$ •••• | |
| Percent / rate | 1,99% ao mês | 1.99% per month | `Intl` percent with 2 decimals. |
| Date | 22/12/2026 · 22 de dez. | 12/22/2026 · Dec 22 | Short date in lists, long in sentences. |
| Time | 14:52 | 2:52 PM | 24 h in pt-BR, 12 h in en-US. |
| Relative | há 5 min · ontem | 5 min ago · yesterday | `Intl.RelativeTimeFormat`. |
| Day windows | 6h às 20h | 6 AM to 8 PM | Fixed in copy (SEC-20). |
| CPF (masked) | •••.456.789-•• | •••.456.789-•• | Same in both; screen readers say "terminado em 89". |
| Phone (masked) | (11) •••••-4321 | (11) •••••-4321 | Brazilian format in both locales. |

**Placeholders** are ICU MessageFormat: `{amount}`, `{time}`, `{deadline_time}`,
`{first_name}`, `{name}`, `{masked_phone}`, `{biometric_name}`, `{n}`, `{date}`. Counts use ICU
plurals: `{n, plural, one {# tentativa} other {# tentativas}}`. In en-US the apostrophe is the
typographic `’` so it never collides with ICU quoting. Quotes are curly (“ ”) in both files.

## 12. Key conventions

- Format `<flow>.<screen>.<element>[.<variant>]`, prefixes `common`, `onb`, `login`, `home`,
  `pix`, `credit`, `sec`, `chal`, `demo`, `show`, `a11y`.
- The JSON files are **flat** (dotted keys as strings). No key is a prefix of another, so the
  engineer can also nest them. To make that true, three spec keys were renamed:
  `sec.hub.codes` → `sec.hub.codes.label`, `sec.report.block` → `sec.report.block.cta`,
  `sec.report.dispute` → `sec.report.dispute.cta`. `sec.logins.row.confirmed` (with a
  `{factor}` word that does not translate cleanly) became three keys
  (`.confirmed_face`, `.confirmed_code`, `.confirmed_password`). `pix.amount.over_limit`
  (with a `{period}` word) became `.over_limit_day` and `.over_limit_night`.
  `home.protected.body.attention` and `pix.held.step.received` keep their names, with new text.
- Both files always have the same key set and change together.
