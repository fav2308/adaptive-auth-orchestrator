# Onboarding (account opening)

**Status:** Draft for PM review · **Kind:** Working
**Entry points:** first launch with no account on the phone (Splash → ONB-01); "Abrir conta"
on the login screen. **Exit:** Home (HOME-01), after the first `login` event.

## Purpose
Open a SYNTHETIC account in under 3 minutes and leave the customer with: a face enrolled and
checked against the face bureau (mandatory, ADR-0032), this phone bound as a trusted device, an
app password, optional biometric unlock, and a clear understanding of what the bank reads from
the phone. Onboarding is the moment trust is earned, so it explains more than any other flow.

## Orchestrator touchpoints

| Moment | What happens | Orchestrator |
|---|---|---|
| ONB-07 selfie | Capture uploaded to the (simulated) biometrics provider; 1:1 + 1:N against the face bureau | Face enrolled with `bureau_checked_at` (ADR-0031 step 2). Not a decision today: onboarding is outside the orchestrator (ADR-0031 A-i). See Q-O1. |
| ONB-08 device binding | Key pair created in the secure enclave / keystore, public key registered | Binding registered for the subject; feeds `device.binding` and device first-seen |
| ONB-14 account ready | First session opens | First `login` event: establishes the habitual device, network and place (ADR-0023) |

## Flow

```mermaid
flowchart LR
  ONB01[01 Welcome] --> ONB02[02 Privacy and consent]
  ONB02 --> ONB03[03 Choose a fictitious customer]
  ONB03 --> ONB04[04 Confirm phone]
  ONB04 --> ONB05[05 Review data]
  ONB05 --> ONB06[06 Selfie intro]
  ONB06 --> ONB07[07 Selfie]
  ONB07 -- passed --> ONB08[08 Bind this phone]
  ONB07 -- "failed / duplicate" --> ONB07R[07R Under review]
  ONB08 --> ONB09[09 App password]
  ONB09 --> ONB10[10 Biometric unlock]
  ONB10 --> ONB11[11 Location and network]
  ONB11 --> ONB12[12 Typing and motion]
  ONB12 --> ONB13[13 Notifications]
  ONB13 --> ONB14[14 Account ready]
```

Stepper: "Etapa {n} de 6" groups the screens into 6 stages: Privacidade (02), Seus dados
(03-05), Rosto (06-07), Este celular (08-10), Proteção (11-13), Pronto (14).

Progress is saved on the phone after each stage (encrypted storage), except the selfie image,
which is never kept. Leaving and coming back resumes at the last stage with "Continuar de onde
parou".

---

## ONB-01 Welcome
**Layout:** full-bleed brand illustration (rings and spark) top 55%; mark + wordmark;
headline; SIMULADO pill; primary "Abrir minha conta"; tertiary "Já tenho conta" (→ LOG-10);
footnote link "Este é um banco fictício" (sheet explaining the demo).
**States:** default; offline (primary still works: onboarding starts offline-tolerant, a
banner says the data will be sent when connected); reduced motion (spark does not pulse).
**Signals:** `device.flags` read silently (sent with the first event later). No permission.
**a11y:** illustration decorative; logo label "Buckyou"; SIMULADO pill reads `a11y.synthetic`.

| Key | Draft pt-BR |
|---|---|
| `onb.welcome.title` | Um banco que protege sem complicar |
| `onb.welcome.body` | Abra sua conta em poucos minutos. Tudo aqui é simulado: nenhum dado ou dinheiro é real. |
| `onb.welcome.cta_open` | Abrir minha conta |
| `onb.welcome.cta_have_account` | Já tenho conta |
| `onb.welcome.demo_link` | Este é um banco fictício |

## ONB-02 Privacy and consent
**Purpose:** say, before any data, what Buckyou reads and why, in the LGPD way: purpose,
what leaves the phone, retention, rights.
**Layout:** title; 3 "what we read" rows (icon + one line each); a "Só sai do celular" box;
links "Aviso de privacidade" and "Termos de uso" (in-app pages, synthetic); one checkbox
"Li e aceito os termos e o aviso de privacidade" (required); primary "Continuar" (disabled
until checked, with helper "Marque para continuar").

```
 Antes de começar: o que lemos do seu celular
 [phone]  O aparelho: se é o mesmo de sempre e se está seguro
 [pin]    A cidade aproximada, nunca o endereço
 [wave]   O ritmo com que você digita e toca, nunca o que você digita
 ┌ Só sai do celular ───────────────────────────────┐
 │ resumos e códigos embaralhados (hash). Nada de   │
 │ coordenadas exatas, nome da rede Wi-Fi ou teclas.│
 └──────────────────────────────────────────────────┘
 Para quê: confirmar que é você e proteger seu dinheiro.
 ☐ Li e aceito os Termos e o Aviso de privacidade
 [ Continuar ]
```
**States:** default; unchecked + tap primary → helper in `danger` with icon; offline OK.
**Signals:** none. **a11y:** checkbox role `checkbox` with state; links are buttons opening
full-screen pages with a close button.

| Key | Draft pt-BR |
|---|---|
| `onb.privacy.title` | Antes de começar: o que lemos do seu celular |
| `onb.privacy.item.device` | O aparelho: se é o mesmo de sempre e se está seguro |
| `onb.privacy.item.place` | A cidade aproximada, nunca o endereço |
| `onb.privacy.item.rhythm` | O ritmo com que você digita e toca, nunca o que você digita |
| `onb.privacy.leaves.title` | Só sai do celular |
| `onb.privacy.leaves.body` | Resumos e códigos embaralhados. Nada de coordenadas exatas, nome da rede Wi-Fi ou teclas. |
| `onb.privacy.purpose` | Para quê: confirmar que é você e proteger seu dinheiro. |
| `onb.privacy.accept` | Li e aceito os Termos e o Aviso de privacidade |
| `onb.privacy.accept_required` | Marque para continuar |

## ONB-03 Choose a fictitious customer
**Purpose:** guarantee no real personal data enters the app. The customer **does not type a
CPF or a name**; they pick a SYNTHETIC persona from the list served by the backend
(`synthetic_cpf`).
**Layout:** title; info banner (synthetic); list of 6 to 10 persona cards (initials avatar,
name, CPF masked "•••.456.789-•• ", city); "Sortear outro" link to shuffle; primary
"Usar este cliente".
**States:** loading (3 skeleton cards); empty/error ("Não conseguimos carregar os clientes
fictícios" + retry); offline (cached list if any, else error with retry); persona already
used on another phone (card shows "Já tem conta" pill and goes to LOG-10 if chosen; see Q-O3).
**Signals:** `behavior.touch` (scroll and tap stats). **a11y:** each card a radio in a
radiogroup "Clientes fictícios", CPF read as "CPF fictício terminado em 89".

| Key | Draft pt-BR |
|---|---|
| `onb.persona.title` | Escolha quem você vai ser |
| `onb.persona.banner` | Para proteger pessoas reais, este app só usa clientes fictícios. |
| `onb.persona.shuffle` | Sortear outros |
| `onb.persona.cta` | Usar este cliente |
| `onb.persona.already` | Já tem conta |

## ONB-04 Confirm phone
**Purpose:** confirm the persona's (synthetic) phone with a code, the same way the bank will
send codes later. In the simulation there is no real SMS: the code arrives as a **demo
notification** (demo-styled banner at the top: "DEMO · Código: 482913"), never as a bank
screen.
**Layout:** title; masked phone; OtpInput; resend link (30 s); primary "Confirmar".
**States:** sending, sent, wrong (3 attempts, then "Tente de novo em alguns minutos"),
expired, offline. **Signals:** `behavior.typing` on the code (first cadence sample).
**Not an orchestrator challenge.**

| Key | Draft pt-BR |
|---|---|
| `onb.phone.title` | Confirme seu celular |
| `onb.phone.body` | Enviamos um código para {masked_phone}. |
| `onb.phone.demo_banner` | DEMO · Código: {code} |

## ONB-05 Review data
**Layout:** SummaryCard (Nome, CPF fictício masked, Celular, E-mail `…@exemplo.test`,
Cidade); edit link back to ONB-03; primary "Está tudo certo".
**States:** default; submit error ("Não conseguimos salvar. Seus dados continuam aqui." +
retry). **Signals:** none new.

| Key | Draft pt-BR |
|---|---|
| `onb.review.title` | Confira seus dados |
| `onb.review.cta` | Está tudo certo |

## ONB-06 Selfie intro
**Purpose:** say why the face is needed now and how it is used later.
**Layout:** illustration (oval + spark, no face); title; 3 bullets; privacy line; primary
"Tirar selfie"; no skip (mandatory, ADR-0032), tertiary "Por que é obrigatório?" (sheet).

| Key | Draft pt-BR |
|---|---|
| `onb.selfie_intro.title` | Agora, uma selfie |
| `onb.selfie_intro.b1` | Comparamos com a base oficial de documentos para confirmar que é você. |
| `onb.selfie_intro.b2` | Depois, ela protege seus Pix e acessos: só o seu rosto confirma. |
| `onb.selfie_intro.b3` | Guardamos só o resultado, nunca a foto. |
| `onb.selfie_intro.why_required` | Por que é obrigatório? |

## ONB-07 Selfie (CHL-04 shell)
Uses the challenge capture of [challenges.md](challenges.md) CHL-03/04 with onboarding copy.
**Outcomes:** matched and no other identities → ONB-08 with `success` haptic; not matched
after 3 tries, or the same face under other CPFs (`other_identities > 0`) → **ONB-07R**. The
customer is never told "seu rosto está em outro CPF".
**Signals:** capture reference only (the image goes to the provider and is deleted on the
phone). Demo panel can pin `capture-demo-bureau-mismatch` or `capture-demo-bureau-duplicate`.

## ONB-07R Under review
**Layout:** shield-clock icon (warning), title, body, "O que acontece agora" (3 steps),
primary "Entendi". The account exists in a **restricted** state: Home opens with a banner
"Cadastro em análise", Pix and credit disabled with the reason. See Q-O5 for the demo deadline.

| Key | Draft pt-BR |
|---|---|
| `onb.review_pending.title` | Estamos analisando seu cadastro |
| `onb.review_pending.body` | Não conseguimos confirmar sua selfie automaticamente. Uma pessoa do nosso time vai olhar, e avisamos você por aqui. |

## ONB-08 Bind this phone
**Purpose:** make this phone the trusted device, and say what that means.
**Layout:** phone-with-link icon; title; body; device row ("{device_model} · este celular");
primary "Confiar neste celular". Processing state: "Criando a chave de segurança deste
celular..." (≤ 1 s). Result: check + "Pronto, este é seu aparelho de confiança".
**States:** key creation failed (rare: secure hardware unavailable or emulator) → info
"Este aparelho não tem o recurso de segurança necessário" + continue in limited mode (more
checks later; Q-O6); offline → wait and retry, progress kept.
**Signals:** `device.binding` created, `device.flags` (emulator, root) attached to the binding.

| Key | Draft pt-BR |
|---|---|
| `onb.bind.title` | Este será seu celular de confiança |
| `onb.bind.body` | Criamos uma chave de segurança que só existe neste aparelho. Num celular novo, vamos pedir para confirmar que é você. |
| `onb.bind.cta` | Confiar neste celular |
| `onb.bind.done` | Pronto, este é seu celular de confiança |

## ONB-09 App password
**Purpose:** create the 4-digit app password (unlock fallback and the transactional password
factor; Q-O4). PinPad twice (create, confirm). Rules shown live: no sequences (1234), no
repeats (1111), not the birth year of the persona.
**Signals:** `behavior.typing` (cadence baseline for the password field: timing only).

| Key | Draft pt-BR |
|---|---|
| `onb.password.title` | Crie sua senha de 4 dígitos |
| `onb.password.confirm_title` | Digite de novo para confirmar |
| `onb.password.rule.sequence` | Evite sequências como 1234 |
| `onb.password.rule.repeat` | Evite números repetidos como 1111 |
| `onb.password.mismatch` | As senhas não são iguais. Vamos tentar de novo. |

## ONB-10 Biometric unlock
**Layout:** icon (Face ID or fingerprint per device capability, from `expo-local-authentication`);
title; body; primary "Usar {biometric_name}"; tertiary "Agora não". Primary opens the native
prompt. States: not available on this phone (screen skipped), not enrolled on the OS ("Ative
no seu celular em Ajustes" + skip), cancelled (stays, no error).

| Key | Draft pt-BR |
|---|---|
| `onb.bio.title` | Entre mais rápido com {biometric_name} |
| `onb.bio.body` | A biometria fica no seu celular. A Buckyou só recebe um "deu certo". |
| `onb.bio.cta` | Usar {biometric_name} |

## ONB-11 Location and network (permission in context)
**Purpose:** our own explainer **before** the OS dialog; the customer can say no and keep
going.
**Layout:** pin + Wi-Fi icons; title; "O que lemos" / "O que sai do celular" two-column
card; "Se você não permitir" line; primary "Permitir localização"; tertiary "Agora não".
On iOS we ask "while using" and accept approximate location; on Android
`ACCESS_COARSE_LOCATION` (fine location is not needed; Wi-Fi id needs it on Android 10+ and
iOS, see Q-A3).

| Lemos | Sai do celular |
|---|---|
| Sua localização, enquanto o app está aberto | Só a cidade aproximada (cerca de 11 km) |
| A rede Wi-Fi em que você está | Um código embaralhado da rede, nunca o nome |

**States:** granted → check and next; denied → next with a quiet note "Tudo bem. Talvez
peçamos mais confirmações." (`ProtectedCard` later shows "Proteção básica"); "don't ask again"
→ never ask again in onboarding; Security center offers it later.

| Key | Draft pt-BR |
|---|---|
| `onb.location.title` | Reconhecer seus lugares de sempre |
| `onb.location.reads` | O que lemos |
| `onb.location.leaves` | O que sai do celular |
| `onb.location.if_no` | Se não permitir, o app funciona normalmente, mas pode pedir mais confirmações. |
| `onb.location.cta` | Permitir localização |
| `onb.location.denied_note` | Tudo bem. Talvez peçamos mais confirmações. |

## ONB-12 Typing and motion
**Purpose:** disclose behavioural signals, which need no OS permission, so nothing is read
silently. Default ON under the fraud-prevention purpose; a switch here and in Security center
turns it off (Q-O7).
**Layout:** wave icon; title; body; an interactive **"Veja na prática"** demo: a small field
where the customer types anything and sees, live, what is kept: "12 teclas · ritmo médio 180
ms · 1 correção". The typed text is shown back crossed out: "isso não é guardado". Primary
"Continuar"; switch "Usar meu ritmo para me proteger" (on).

| Key | Draft pt-BR |
|---|---|
| `onb.rhythm.title` | Seu jeito de digitar também protege você |
| `onb.rhythm.body` | Medimos o ritmo e a força dos toques, e se o celular está na mão. Nunca o que você escreve. |
| `onb.rhythm.try` | Veja na prática |
| `onb.rhythm.kept` | {keys} teclas · ritmo médio {ms} ms · {fixes} correções |
| `onb.rhythm.not_kept` | O texto não é guardado nem enviado. |
| `onb.rhythm.switch` | Usar meu ritmo para me proteger |

## ONB-13 Notifications
Explainer then OS prompt (Android 13+ `POST_NOTIFICATIONS`, iOS). Purpose: Pix received/sent
and security alerts ("novo acesso de outro celular"). Optional, "Agora não" allowed.

| Key | Draft pt-BR |
|---|---|
| `onb.notif.title` | Avisos de segurança na hora |
| `onb.notif.body` | Avisamos quando um Pix sair e quando alguém tentar entrar de outro celular. |

## ONB-14 Account ready
**Layout:** ring illustration fills with the spark (480 ms once, static with reduced
motion); "Sua conta está pronta, {first_name}"; SIMULADO pill; card "Saldo inicial simulado
R$ {amount}"; card "Nos primeiros 30 dias" (new-account Pix rule, wording per Q-P1); a
summary of what is protecting them (face ✓, celular de confiança ✓, localização ✓/—,
ritmo ✓/—); primary "Ir para o início".
**Event:** the primary fires the first `login` (consumer per Q-A2); on allow → HOME-01; a
step-up here would be unusual but uses challenges.md.
**Haptic:** `success` on appear.

| Key | Draft pt-BR |
|---|---|
| `onb.ready.title` | Sua conta está pronta, {first_name} |
| `onb.ready.balance` | Saldo inicial simulado |
| `onb.ready.first_days.title` | Nos primeiros 30 dias |
| `onb.ready.first_days.body` | Pix que somam mais de R$ 3.000 em 24 horas passam por uma análise rápida. |
| `onb.ready.protection` | O que já protege você |
| `onb.ready.cta` | Ir para o início |
