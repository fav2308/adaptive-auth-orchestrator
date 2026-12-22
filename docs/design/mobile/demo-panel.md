# Demo scenario panel

**Status:** Draft for PM review, aligned with ADR-0052 §3 · **Kind:** Working (demo tool, not part of the bank)
**Purpose:** let the PM or a presenter make the orchestrator react live. The panel turns one of
the five **ADR-0052 scenarios** on. Every event sent while it is on carries
`app_signals.source = "scenario"` and `app_signals.scenario = <id>`, so the decision runs the
same path as in real use, is marked as demo everywhere (audit, lake `app_scenario`, dashboard
"DEMO" badge) and is **never learned from** (features, baseline, backtests, agents skip it).

## Non-negotiables
- **It must look like a developer tool, never like Buckyou.** Own tokens (`demo.*` in
  `tokens.ts`): near-black background, hazard-yellow accent, JetBrains Mono, a striped header.
  Same in light and dark. No Buckyou logo inside the panel.
- **A persistent DEMO banner on every screen while a scenario is on** (ADR-0052 §3): a 28 pt
  hazard-striped strip under the status bar, "DEMO · {scenario}" in mono. Tapping it opens the
  panel. It is part of the screen layout (content moves down), never a floating overlay that
  could hide a bank message.
- **Only SYNTHETIC values.** Far cells from a fixed list, random hashes, synthetic keys.
- **Enabled by an app build flag** (`EXPO_PUBLIC_DEMO_PANEL=1`, Q-D1). Server side, directives
  work only with `AAO_DEMO_SCENARIOS=true`, never in `production`, and only for the `bank-app`
  consumer (`demo = true`). With directives off, events are still marked but the simulators
  behave normally; the panel says so.
- **No reason codes or scores in the app**, not even here: the app never receives them. The
  panel shows the outcome and links to the operator dashboard for the trace.

## Entry points
- Long-press 2 s on the Buckyou mark on ONB-01, LOG-01, the pull-to-refresh header of Home and
  Você > Sobre. A `warning` haptic at 2 s, then the panel slides up (cross-fade with reduced
  motion).
- Você > Sobre > tap the version number 7 times.
- **Accessible path:** the mark exposes an `accessibilityAction` "Abrir painel de demonstração"
  when the flag is on, so VoiceOver/TalkBack users are not excluded by a long-press.
- Available before login (ONB-01, LOG-01), because `new_device` and `travel` must be set before
  the `login` or binding event.

## DEMO-01 Panel

```
 ┌───────────────────────────────────────────────┐
 │/////// DEMO · NÃO FAZ PARTE DO BANCO ///////  ✕│  <- hazard stripes, mono, yellow on black
 │ cliente: Marina S. (bank-cust-3)               │
 │ diretivas do servidor: ligadas                 │  <- or "desligadas: só marcação"
 ├───────────────────────────────────────────────┤
 │ CENÁRIO ATIVO: travel             [Desligar]   │
 ├───────────────────────────────────────────────┤
 │ CENÁRIOS (um por vez)                           │
 │ (•) travel      geo → célula distante (Recife ▾)│
 │ ( ) new_wifi    novo wifi_hash aleatório        │
 │ ( ) sim_swap    operadora: chip trocado há 1 dia│
 │ ( ) pix_burst   5 x R$ 700, 1 a cada 20 s [Rodar]│
 │ ( ) new_device  novo install_id: força vínculo  │
 ├───────────────────────────────────────────────┤
 │ ÚLTIMOS EVENTOS                                 │
 │ 14:22:05 pix  R$ 3.500  manual_review           │
 │          why: new_account · prazo 14:52  ↗      │
 │ 14:20:11 login allow                        ↗   │
 └───────────────────────────────────────────────┘
```

### Scenarios (exactly ADR-0052 §3; one active at a time)

| Scenario id | The app overrides | Server-side simulators (demo directives) | Expected reaction (active policy) |
|---|---|---|---|
| `travel` | `geo.geohash` → a synthetic far cell; picker of fixed cells labelled for humans (Recife, Porto Alegre, Manaus, Brasília) | device sim: `location_mismatch` | `LOCATION_MISMATCH` points, habitual context off → step-up on login/Pix |
| `new_wifi` | a fresh random `network.wifi_hash` (also on iPhone, where the real hash is usually `null`) | none | New network: habitual context off; `WIFI_NEW_NETWORK` in shadow (`rules-v4`) |
| `sim_swap` | nothing | SIM sim: changed 1 day ago | OTP ruled out (`SIM_CHANGED_RECENTLY`) → face instead (CHL-05 "desta vez não vamos usar código") |
| `pix_burst` | nothing; "Rodar" sends N **real** Pix fast to a synthetic key, one idempotency key each | none; velocity is the orchestrator's `PixVolumeStore` | New account: total crosses R$ 3.000 → held (PIX-25); `PIX_VELOCITY_1H` in shadow |
| `new_device` | a fresh `install_id` (with confirm): the app forgets its binding and returns to LOG-10 | none | `profile_change` binding → face (LOG-12); with 2 phones bound, LOG-13 |

Applying a scenario: `selection` haptic, a mono toast "cenário ativo: travel → Recife". The
scenario persists across app restarts until "Desligar", so a presenter can set it up before the
audience sees the app.

**Active vs shadow (ADR-0052 q17):** only existing signals change the live decision (device,
SIM, bureau, Pix limit). App-signal rules (`WIFI_NEW_NETWORK`, `PIX_VELOCITY_1H`, cadence) show
as shadow divergence in the dashboard. The panel's log line says "efeito no shadow" for those.

### Event log
Last 20 events from this install: time, use case, amount, outcome, factor family, the
`why_category`, the review deadline, scenario id, and "↗" that opens the decision in the
operator dashboard's decision explorer (ADR-0045), where the score and reason codes live.
"Copiar" copies the row (without `app_signals` values) for bug reports.

### Other tools
- **Cliente:** switch to another of the 5 synthetic customers (signs out, keeps the scenario).
- **Resetar app:** wipes local data (install id, secret, cached balance, onboarding progress)
  after a typed confirmation "RESET". The bank-side binding stays until removed in SEC-10.
- **Ambiente:** API base URL and whether server directives are on (read-only).

### Proposed for later (not in `app-signals-v1`, not built now)
Unusual typing profiles, a forced next-face outcome (pinned captures), emulator/root overrides
and provider outages were in the first draft. ADR-0052 does not list them as scenarios, so they
are **out of the build** and kept as Q-D5 for a future contract version.

## States
| State | Behaviour |
|---|---|
| Server directives off | Header line "diretivas desligadas: eventos só marcados"; `travel` still overrides `geo`, `sim_swap` has no effect (row note) |
| Offline | Scenario can be switched; `pix_burst` disabled |
| Burst running | Progress "3/5 enviados", each result appended to the log; "Parar" |
| Flag off | Panel unreachable; no banner ever shown |

## Copy keys (pt-BR draft, mono style; scenario ids stay in English as in the ADR)
| Key | Draft pt-BR |
|---|---|
| `demo.header` | DEMO · NÃO FAZ PARTE DO BANCO |
| `demo.banner` | DEMO · {scenario} |
| `demo.active` | Cenário ativo: {scenario} |
| `demo.off` | Desligar |
| `demo.directives.on` | diretivas do servidor: ligadas |
| `demo.directives.off` | diretivas desligadas: eventos só marcados |
| `demo.scenario.travel` | geo → célula distante |
| `demo.scenario.new_wifi` | novo wifi_hash aleatório |
| `demo.scenario.sim_swap` | operadora: chip trocado há 1 dia |
| `demo.scenario.pix_burst` | {count} x {amount}, 1 a cada {seconds} s |
| `demo.scenario.new_device` | novo install_id: força vínculo |
| `demo.burst.run` | Rodar |
| `demo.log.title` | Últimos eventos |
| `demo.log.shadow` | efeito no shadow |
| `a11y.demo.open_action` | Abrir painel de demonstração |
| `a11y.demo.banner` | Modo demonstração ligado: {scenario}. Toque para abrir o painel. |

## Accessibility
Demo tokens pass AA (`CONTRAST.demo` in tokens.ts). All controls 48 pt. Stripes are decorative.
The header is read as "Painel de demonstração, não faz parte do banco". The banner is announced
once when a scenario turns on, not on every screen.
