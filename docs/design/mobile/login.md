# Login, unlock, new device and forgot password

**Status:** Draft for PM review · **Kind:** Working
**Entry points:** cold start with an account on the phone (LOG-01); return after 5 min in the
background (LOG-01, Q-L1); "Já tenho conta" on ONB-01 or a phone with no binding (LOG-10);
"Esqueci minha senha" (LOG-20).
**Orchestrator events:** `login` for every access; `profile_change` for binding a new device
and for a new password (Q-O2). Policy-v4 asks face 1:1 on every profile change (ADR-0027).

## Signals sent with a `login` event

| Signal | Source on this flow |
|---|---|
| `device.binding` | Signature with the bound key (LOG-01) or "not bound" (LOG-10) |
| `device.flags` | Emulator, root/jailbreak, OS and app version |
| `location.coarse` | City/geohash if location is allowed, else absent ("unknown is never habitual", ADR-0023) |
| `network.hash` | Salted hash of the current Wi-Fi or carrier, network type |
| `behavior.typing` | Only when the password is typed (LOG-01 fallback, LOG-11) |
| `behavior.motion` | Held in hand vs resting during unlock |
| `session.flow` | Time from app open to unlock |

## Flow

```mermaid
flowchart TD
  Open([App opens]) --> Bound{Phone bound?}
  Bound -- yes --> L01[LOG-01 Unlock]
  Bound -- no --> L10[LOG-10 Who are you]
  L01 -- "biometric OK or password" --> Ev1((login event))
  L10 --> L11[LOG-11 Password] --> Ev2((login event, new device))
  Ev1 & Ev2 --> D{decision}
  D -- allow --> Next{new device?}
  D -- step_up --> CH[challenges.md] --> Next
  D -- deny --> L04[LOG-04 Access denied]
  Next -- no --> Home([HOME-01])
  Next -- yes --> L14[LOG-14 Trust this phone?]
  L14 -- "Confiar" --> Ev3((profile_change: device binding)) --> F[CHL-03 Face] --> L15[LOG-15 Bound] --> Home
  L14 -- "Agora não" --> Home2([HOME-01 limited session])
```

---

## LOG-01 Unlock (bound phone, returning customer)
**Purpose:** in one gesture, back into the account. Zero friction when the orchestrator allows.
**Layout:** mark centred (top third); "Olá, {first_name}"; the native biometric prompt opens
automatically on appear (once); below, a big PIN dots row + PinPad is **not** shown until
the customer taps "Usar senha" or the prompt fails; footer: "Não é você? Trocar de conta"
(signs out of this phone after a confirmation), "Esqueci minha senha".

```
            [b]  buckyou
          Olá, Marina
     ┌───────────────────────┐
     │  (Face ID prompt,     │   <- native, system UI
     │   system)             │
     └───────────────────────┘
          Usar senha
   Esqueci minha senha · Não é você?
```

| State | Behaviour |
|---|---|
| Prompt shown | System UI. a11y: the system announces it |
| Biometric OK | Local unlock → `login` event; a 1-frame transition to Home skeleton |
| Biometric cancelled | Stays; "Usar senha" and "Tentar biometria" visible |
| Biometric locked out (OS) | Password only, note "Use sua senha desta vez" |
| Password wrong | CHL-01 rules (3 tries). After 3: LOG-04 variant "Senha bloqueada" + LOG-20 |
| Deciding > 1 s | Home skeleton with `common.progress.deciding` under the greeting |
| Step-up | challenges.md (why: e.g. `common.why.new_place` after travel) |
| Deny | LOG-04 |
| Offline | "Sem conexão. Você pode ver seu último saldo salvo." + "Ver saldo salvo" (read-only cached Home, no money actions); the `login` event is sent when back online before any action |
| Biometrics changed on the OS (new fingerprint added) | Keychain item invalidated → password required once, note `login.unlock.bio_changed` |

| Key | Draft pt-BR |
|---|---|
| `login.unlock.greeting` | Olá, {first_name} |
| `login.unlock.use_password` | Usar senha |
| `login.unlock.retry_bio` | Tentar {biometric_name} de novo |
| `login.unlock.not_you` | Não é você? |
| `login.unlock.forgot` | Esqueci minha senha |
| `login.unlock.bio_changed` | A biometria do seu celular mudou. Use sua senha desta vez para reativar. |
| `login.unlock.offline` | Sem conexão. Você pode ver seu último saldo salvo. |

## LOG-04 Access denied
CHL-20 login variant. Title "Não conseguimos confirmar seu acesso", body "Por segurança, não
entramos na conta agora.", next steps: try on the usual phone, recover access (LOG-20), chat.
"Não fui eu" → SEC-30 report (available without being logged in: a reduced report form).

## LOG-10 Login on a new device: who are you
**Purpose:** a returning customer on a phone that is not bound. Same synthetic rule as
onboarding: choose the persona, never type a real CPF.
**Layout:** title; persona list filtered to those **with an account** ("Clientes com conta");
primary "Continuar".
**States:** loading, empty ("Nenhum cliente fictício com conta ainda" + "Abrir conta"),
error, offline (blocked: "Precisamos de conexão para entrar num celular novo").

| Key | Draft pt-BR |
|---|---|
| `login.new.title` | Entrar num celular novo |
| `login.new.body` | Escolha o cliente fictício da sua conta. |

## LOG-11 Password on a new device
PinPad + "Esqueci minha senha". On submit: `login` event with `device.binding = none`. The
customer sees `common.progress.deciding` if slow. Expected step-up (`DEVICE_NEW`):
CHL-02 or CHL-03 with `common.why.new_device`.
**Signals:** `behavior.typing` (cadence compared with the baseline set in ONB-09),
`behavior.motion`, `location.coarse` (if allowed on this phone; the permission is asked after
login, not before), `network.hash`.

## LOG-14 Trust this phone?
**Purpose:** after a successful login on a new phone, offer to bind it. Binding is a profile
change: one face check.
**Layout:** phone-with-link icon; title; body; what changes (2 bullets: "Este celular passa a
ser o de confiança", "O anterior ({old_device}) deixa de ser" per Q-L2); primary "Confiar
neste celular"; tertiary "Agora não".
**Events:** primary → `profile_change` (device binding) → CHL-03 face (why: "Para trocar seu
celular de confiança, confirmamos pelo seu rosto.") → LOG-15. If no face enrolled → CHL-04
or review (ADR-0027/0031). "Agora não" → Home in **limited session** (banner "Este celular
ainda não é de confiança"; money actions ask for confirmation per policy; Q-L3).

| Key | Draft pt-BR |
|---|---|
| `login.bind.title` | Confiar neste celular? |
| `login.bind.b1` | Ele passa a ser seu celular de confiança. |
| `login.bind.b2` | O {old_device} deixa de ser. |
| `login.bind.why_face` | Para trocar seu celular de confiança, confirmamos pelo seu rosto. |
| `login.bind.cta` | Confiar neste celular |
| `login.bind.later` | Agora não |
| `login.bind.limited_banner` | Este celular ainda não é de confiança. |

## LOG-15 Phone bound
Check (`success` haptic), "Pronto. Este é seu celular de confiança.", note "Avisamos seu
celular anterior." (security notification there, Q-L2), primary "Ir para o início". Then the
in-context permission explainers (ONB-11/12/13 screens reused) for this new phone.

## LOG-20 Forgot password
**Purpose:** reset the 4-digit password safely, without a call centre.
**Steps:** LOG-20 explain ("Vamos confirmar pelo seu rosto e você cria uma senha nova") →
`profile_change` event (password reset) → CHL-03 face (or CHL-04 selfie if no face) → LOG-21
new password (PinPad x2, ONB-09 rules) → LOG-22 done ("Senha nova criada").
**From a new phone:** the same, then LOG-14.
**Failure:** face exhausted → CHL-21 B (codes paused, ADR-0027) + "Falar com a gente".
Review (no face) → CHL-22 "Vamos analisar".

| Key | Draft pt-BR |
|---|---|
| `login.forgot.title` | Vamos criar uma senha nova |
| `login.forgot.body` | Primeiro, confirmamos que é você pelo seu rosto. Leva menos de um minuto. |
| `login.forgot.done` | Senha nova criada |

## Accessibility notes
- The native biometric prompt is the accessible path on both platforms; the password path
  never depends on it.
- Auto-opening the biometric prompt happens once per appear; with VoiceOver/TalkBack running,
  it does not auto-open (the customer chooses), to avoid trapping focus.
- No time limit on the password screen.
