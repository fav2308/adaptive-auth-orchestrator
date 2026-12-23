# Login, unlock, new device and forgot password

**Status:** Draft for PM review, aligned with ADR-0052 · **Kind:** Working
**Entry points:** cold start with a bound install (LOG-01); return after the session's **10-minute
idle timeout** (LOG-01, ADR-0052 q4); "Já tenho conta" on ONB-01 or an install that is not bound
(LOG-10); "Esqueci minha senha" (LOG-20).
**Orchestrator events** (consumer `bank-app`, through the bank backend):
- `login` on a bound install;
- `profile_change` to bind a new install (ADR-0052 q2: floor substantial, face per ADR-0027)
  and to reset the password.

**Rules from ADR-0052 that shape this flow**
- A session is bound to one customer **and one install**. An install that is not bound never
  gets a session: there is no "limited session" on a new phone.
- Up to **2 bound installs** per customer (q3). Binding a third asks which one to replace.
- If the bank cannot reach the orchestrator, **login is refused** (503
  `ORCHESTRATOR_UNAVAILABLE`, q1). There is no read-only session; LOG-05 explains calmly.

## `app_signals` sent on this flow

| Field | On this flow |
|---|---|
| `typing.*` with `typing.field = "password"` | Only when the password is typed (LOG-01 fallback, LOG-11). Not after a biometric unlock |
| `touch.*` | Taps on the unlock / login screens |
| `geo.geohash`, `geo.permission` | If location is allowed on this install; else `null` and `denied`/`unavailable` |
| `network.kind`, `network.wifi_hash` | Always `kind`; `wifi_hash` on Wi-Fi when the OS gives the SSID |
| `device.*` | platform, OS major, physical, rooted (Android), app version |
| `source`, `scenario` | `scenario` + id when the demo panel is on (`travel`, `new_wifi`, `sim_swap`, `new_device`) |

## Flow

```mermaid
flowchart TD
  Open([App opens]) --> Bound{Install bound?}
  Bound -- yes --> L01[LOG-01 Unlock]
  Bound -- no --> L10[LOG-10 Who are you]
  L01 -- "biometric OK or password" --> Ev1((login))
  L10 --> L11[LOG-11 Password] -- "bank checks password" --> Full{2 installs bound?}
  Full -- yes --> L13[LOG-13 Replace which phone?] --> Ev2
  Full -- no --> Ev2((profile_change: bind install))
  Ev1 --> D{decision}
  Ev2 --> D
  D -- allow --> Home([HOME-01])
  D -- step_up --> CH[challenges.md: face on a binding] --> Home
  D -- deny --> L04[LOG-04 Access denied]
  D -- "orchestrator unreachable" --> L05[LOG-05 Can't confirm now]
```

---

## LOG-01 Unlock (bound install, returning customer)
**Purpose:** in one gesture, back into the account. Zero friction when the orchestrator allows.
**Layout:** mark centred (top third); "Olá, {first_name}"; the native biometric prompt opens
automatically on appear (once); PinPad only after "Usar senha" or a failed prompt; footer: "Não
é você? Trocar de conta" (signs out after a confirmation), "Esqueci minha senha".

```
            [o]  orla
          Olá, Marina
     ┌───────────────────────┐
     │  (Face ID prompt,     │   <- native, system UI
     │   system)             │
     └───────────────────────┘
          Usar senha
   Esqueci minha senha · Não é você?
```

The native biometric unlocks the password stored on the phone (`expo-local-authentication` +
`expo-secure-store`); the bank still checks the password and the orchestrator still decides.

| State | Behaviour |
|---|---|
| Prompt shown | System UI, announced by the system |
| Biometric OK | `login` event; a 1-frame transition to the Home skeleton |
| Biometric cancelled | Stays; "Usar senha" and "Tentar biometria" visible |
| Biometric locked out (OS) | Password only, note "Use sua senha desta vez" |
| Password wrong | CHL-01 rules (3 tries). After 3: LOG-04 variant "Senha bloqueada" + LOG-20 |
| Deciding > 1 s | Home skeleton with `common.progress.deciding` under the greeting |
| Step-up | challenges.md (why from the bank backend, e.g. `common.why.new_place` after travel) |
| Deny | LOG-04 |
| Orchestrator unreachable | LOG-05 |
| Offline (no network on the phone) | "Sem conexão. Conecte-se para entrar." + "Tentar de novo". No cached balance before login (q1: no read-only session) |
| Biometrics changed on the OS | Stored item invalidated → password once, `login.unlock.bio_changed` |
| Session idle 10 min | Any action returns here with "Por segurança, saímos depois de 10 minutos sem uso." |

| Key | Draft pt-BR |
|---|---|
| `login.unlock.greeting` | Olá, {first_name} |
| `login.unlock.use_password` | Usar senha |
| `login.unlock.retry_bio` | Tentar {biometric_name} de novo |
| `login.unlock.not_you` | Não é você? |
| `login.unlock.forgot` | Esqueci minha senha |
| `login.unlock.bio_changed` | A biometria do seu celular mudou. Use sua senha desta vez para reativar. |
| `login.unlock.offline` | Sem conexão. Conecte-se para entrar. |
| `login.unlock.idle` | Por segurança, saímos depois de 10 minutos sem uso. |

## LOG-04 Access denied
CHL-20 login variant. Title "Não conseguimos confirmar seu acesso", body "Por segurança, não
entramos na conta agora.", next steps: try on your usual phone, recover access (LOG-20), chat.
"Não fui eu" → SEC-30 report (a reduced form, available without a session).

## LOG-05 Can't confirm now (orchestrator unreachable, 503)
**Purpose:** a calm refusal when the bank cannot get a decision (ADR-0052 q1). Not the
customer's fault, not a block.
**Layout:** cloud-off icon (neutral, `muted`), title, body, primary "Tentar de novo" (the same
request again, with the **same** idempotency key: the bank records only successful answers, so
a 503 runs again, and the answer goes back to the screen that made the call; ADR-0052 5.5
notes), tertiary "Ver status do app" (showcase). No `error` haptic.

| Key | Draft pt-BR |
|---|---|
| `login.unavailable.title` | Não conseguimos confirmar seu acesso agora |
| `login.unavailable.body` | É uma instabilidade do nosso lado. Sua conta e seu dinheiro estão seguros. Tente de novo em alguns minutos. |
| `login.unavailable.retry` | Tentar de novo |

## LOG-10 Login on a new install: who are you
**Purpose:** a returning customer on an install that is not bound. No typed CPF: the person
picks their customer from the bank's SYNTHETIC customers with an account (the 5 seeded demo
customers plus any opened in onboarding), shown by handle and masked synthetic CPF.
**States:** loading, empty ("Nenhum cliente fictício com conta ainda" + "Abrir conta"), error,
offline ("Precisamos de conexão para entrar num celular novo").

| Key | Draft pt-BR |
|---|---|
| `login.new.title` | Entrar num celular novo |
| `login.new.body` | Escolha o cliente fictício da sua conta. |

## LOG-11 Password on a new install
PinPad + "Esqueci minha senha". The bank checks the password; if correct, LOG-12 explains the
binding and the app sends the `profile_change` (bind install). Expected step-up: face (CHL-03;
or the bureau selfie CHL-04 if no face is enrolled). Why: "Para usar a conta num celular novo,
confirmamos pelo seu rosto."
**Signals:** `typing.*` (`field = password`), `touch.*`, `device.*`, `network.*`, `geo.*` if the
OS already granted location to this install (we ask after binding, not before).

## LOG-12 Binding explained (before the decision)
One screen, no choice to skip (no session exists without binding): phone-with-link icon;
"Este celular vai ser um dos seus aparelhos de confiança"; bullets "Você pode ter até 2
celulares de confiança", "Vamos confirmar pelo seu rosto"; primary "Continuar".

| Key | Draft pt-BR |
|---|---|
| `login.bind.title` | Vamos vincular este celular à sua conta |
| `login.bind.b1` | Você pode ter até 2 celulares de confiança. |
| `login.bind.b2` | Para isso, confirmamos pelo seu rosto. |
| `login.bind.why_face` | Para usar a conta num celular novo, confirmamos pelo seu rosto. |
| `login.bind.cta` | Continuar |

## LOG-13 Replace which phone? (2 installs already bound)
List of the 2 bound installs (label from `device.platform` + OS major, e.g. "iPhone · iOS 18",
plus "vinculado em {date}" and "último acesso {relative}"); radio choice; primary "Substituir
este". The replaced install loses its binding and its session only after the new binding
passes. Then LOG-12 flow.

| Key | Draft pt-BR |
|---|---|
| `login.replace.title` | Você já tem 2 celulares de confiança |
| `login.replace.body` | Escolha qual este celular vai substituir. |
| `login.replace.cta` | Substituir este |

## LOG-15 Phone bound
Check (`success` haptic), "Pronto. Este celular agora é de confiança.", note "Avisamos seus
outros celulares." (security notification there), primary "Ir para o início". Then the
permission explainers (ONB-11/12/13 reused) for this install.

## LOG-20 Forgot password
**Steps:** LOG-20 explain → `profile_change` (password reset) → CHL-03 face (or CHL-04 selfie if
no face) → LOG-21 new password (PinPad x2, ONB-09 rules) → LOG-22 done.
**From a new install:** the same, and the binding is part of the same decision (5.3 to confirm,
Q-L4).
**Failure:** face exhausted → CHL-21 B (codes paused, ADR-0027) + "Falar com a gente". Review
(no face) → CHL-22 "Vamos analisar".

| Key | Draft pt-BR |
|---|---|
| `login.forgot.title` | Vamos criar uma senha nova |
| `login.forgot.body` | Primeiro, confirmamos que é você pelo seu rosto. Leva menos de um minuto. |
| `login.forgot.done` | Senha nova criada |

## Accessibility notes
- The native biometric prompt is the accessible path on both platforms; the password path
  never depends on it.
- With VoiceOver/TalkBack running, the biometric prompt does not auto-open.
- No time limit on the password screen. The 10-minute idle timeout is announced when it
  happens, and the customer returns to where they were after unlocking (WCAG 2.2.5 spirit).
