# Demo scenario panel

**Status:** Draft for PM review · **Kind:** Working (demo tool, not part of the bank)
**Purpose:** let the PM or a presenter make the orchestrator react live: travel, a new Wi-Fi,
a SIM swap, a Pix burst, a new device, unusual typing. It overrides the **derived signals** the
app sends (and, where the signal lives on the server, asks the simulators), so the same
decision path runs as in real use.

## Non-negotiables
- **It must look like a developer tool, never like Buckyou.** Own tokens (`demo.*` in
  `tokens.ts`): near-black background, hazard-yellow accent, JetBrains Mono, a striped
  header. Same in light and dark. No Buckyou logo inside the panel.
- **Visible while active.** Any active override shows a demo chip on Home and on LOG-01
  ("DEMO · Viagem: Recife") in demo tokens. One tap opens the panel; "Resetar" clears all.
- **Only SYNTHETIC values.** Cities from a fixed list, generated network hashes, synthetic
  keys.
- **Enabled by build flag** (`EXPO_PUBLIC_DEMO_PANEL=1`, Q-D1). Without it, the entry points
  do nothing.

## Entry points
- Long-press 2 s on the Buckyou mark on ONB-01, LOG-01, the pull-to-refresh header of Home
  and Você > Sobre. A `warning` haptic at 2 s, then the panel slides up (cross-fade with
  reduced motion).
- Você > Sobre > tap the version number 7 times (Android-style, discoverable for presenters).
- **Accessible path:** the mark exposes an `accessibilityAction` "Abrir painel de demonstração"
  when the flag is on, so VoiceOver/TalkBack users are not excluded by a long-press.
- Before login (ONB-01, LOG-01) the panel is available, because "new device" and "travel" must
  be set before the `login` event.

## DEMO-01 Panel

```
 ┌───────────────────────────────────────────────┐
 │/////// DEMO · NÃO FAZ PARTE DO BANCO ///////  ✕│  <- hazard stripes, mono, yellow on black
 │ cliente: Marina S. (synthetic_cpf …-45)        │
 │ ambiente: local · orquestrador: policy-v4      │
 ├───────────────────────────────────────────────┤
 │ ATIVOS (2)                        [Resetar]    │
 │ • viagem → Recife   • wifi novo                │
 ├───────────────────────────────────────────────┤
 │ CENÁRIOS                                        │
 │ [✈ Viagem]       cidade: (Recife ▾)   [ off ]  │
 │ [⌁ Wi-Fi novo]   gera um novo hash    [ off ]  │
 │ [▣ Troca de chip] (hoje ▾)            [ off ]  │
 │ [⚡ Rajada de Pix] 5 x R$ 700 em 2 min [Rodar]  │
 │ [📱 Celular novo]  esquece o vínculo  [Aplicar]│
 │ [⌨ Digitação]    (robótica ▾)         [ off ]  │
 │ [🙂 Próximo rosto] (não confere ▾)     [ off ]  │
 │ [⚙ Provedores]   device / bureau / OTP fora    │
 ├───────────────────────────────────────────────┤
 │ ÚLTIMOS EVENTOS                                 │
 │ 14:22:05 pix  R$ 3.500  manual_review  NEW_ACC…│
 │          prazo 14:52 · score 41 · abrir ↗      │
 │ 14:20:11 login allow · score 12 · HABITUAL_CTX │
 └───────────────────────────────────────────────┘
```

### Scenarios

| Scenario | Control | What it changes | Where | Expected reaction (policy-v4, SYNTHETIC) |
|---|---|---|---|---|
| **Viagem** (travel) | Switch + city picker: Recife, Porto Alegre, Manaus, Brasília, Lisboa | `location.coarse` replaced by the city's cell | App | Habitual-context trust lost; `LOCATION_MISMATCH` may add points → step-up on login/Pix |
| **Wi-Fi novo** | Switch | `network.hash` replaced by a fresh random hash | App | Network not in `networks_90d` → habitual context off |
| **Troca de chip** (SIM swap) | Switch + "hoje", "há 3 dias", "há 10 dias", "operadora fora do ar" | Carrier answer for this subject | **Server simulator** (Q-D2) | OTP ruled out (`SIM_CHANGED_RECENTLY` / `SIM_CHECK_UNAVAILABLE`) → face instead (CHL-05) |
| **Rajada de Pix** (burst) | Count, value, interval; "Rodar" | Sends N real `pix` events to a synthetic key, one idempotency key each | App | New account: total crosses R$ 3.000 → held (PIX-25) |
| **Celular novo** | "Aplicar" (with confirm) | Forgets the local binding and generates a new device id; app returns to LOG-10 | App | `DEVICE_NEW` → step-up, then LOG-14 binding with face |
| **Digitação** | Switch + profile: robótica (constant 40 ms), colada (paste on every field), hesitante (long pauses), outra pessoa (cadence far from baseline) | `behavior.typing` replaced | App | Depends on ADR-0052 scoring of behaviour (Q-D4) |
| **Próximo rosto** | Switch + "confere", "não confere", "duplicado (outros CPFs)" | Next face capture uses a pinned reference (`capture-demo-bureau-mismatch`, `capture-demo-bureau-duplicate`) | Server simulator | CHL-03 retry / CHL-21 / onboarding review |
| **Emulador / root** | Switches | `device.flags` | App | Strong signals; deny or high step-up |
| **Provedores** | Switches: device fingerprint fora, bureau fora, envio de código falha | Simulator behaviour | Server simulator (Q-D2) | Login degrades with more friction; high-value Pix denied; bureau-only outage on login adds points (ADR-0024); OTP send fails → fallback |

Applying a scenario: `selection` haptic, a mono toast "cenário ativo: viagem → Recife".
Overrides persist across app restarts until "Resetar" (so a presenter can set up before
opening the app in front of an audience).

### Event log
Last 20 events from this phone: time, use case, amount, outcome, factor, score, top reason
codes, review deadline, and "abrir ↗" that opens the decision in the operator dashboard's
decision explorer (ADR-0045) in the browser. Reason codes and the score appear **only here**,
never in bank screens. Copy rows as JSON for bug reports.

### Other tools
- **Cliente:** switch persona (signs out, keeps overrides).
- **Resetar app:** wipes local data (binding, cached balance, onboarding progress) after a
  typed confirmation "RESET".
- **Ambiente:** API base URL (read-only label), policy version reported by the API.

## States
| State | Behaviour |
|---|---|
| Server simulator control unavailable | That row shows "indisponível neste ambiente" and is disabled |
| Offline | App-side scenarios still toggle; server-side rows disabled; burst disabled |
| Burst running | Progress "3/5 enviados", each result appended to the log; "Parar" |
| Flag off | Panel not reachable; no chip ever shown |

## Copy keys (pt-BR draft, mono style; the copywriter may keep these terse)
| Key | Draft pt-BR |
|---|---|
| `demo.header` | DEMO · NÃO FAZ PARTE DO BANCO |
| `demo.active` | Ativos ({n}) |
| `demo.reset` | Resetar |
| `demo.scenario.travel` | Viagem |
| `demo.scenario.new_wifi` | Wi-Fi novo |
| `demo.scenario.sim_swap` | Troca de chip |
| `demo.scenario.pix_burst` | Rajada de Pix |
| `demo.scenario.new_device` | Celular novo |
| `demo.scenario.typing` | Digitação |
| `demo.scenario.next_face` | Próximo rosto |
| `demo.scenario.device_flags` | Emulador / root |
| `demo.scenario.providers` | Provedores |
| `demo.chip` | DEMO · {scenario} |
| `demo.log.title` | Últimos eventos |
| `demo.log.open` | abrir ↗ |
| `demo.unavailable` | indisponível neste ambiente |
| `a11y.demo.open_action` | Abrir painel de demonstração |

## Accessibility
Demo tokens pass AA (`CONTRAST.demo` in tokens.ts). All controls 48 pt. Stripes are
decorative. The header is read as "Painel de demonstração, não faz parte do banco".
