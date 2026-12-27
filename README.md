# Adaptive Auth Orchestrator

> Risk-based authentication orchestration for **login, Pix and credit** flows. Frictionless when
> risk is low, the *right* challenge when it is not, and every cent of cost **attributed to the
> cost center that consumed it**.

![CI](https://github.com/fav2308/adaptive-auth-orchestrator/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-MIT-blue)
![Status](https://img.shields.io/badge/status-phase%203%20done-green)

> **Portfolio project.** Built from zero with AI-assisted development (vibecoding + agentic AI)
> under human product ownership. See [`docs/ai-development-log.md`](docs/ai-development-log.md)
> for how work was split between human and agents. Uses simulated providers and synthetic data only.

## The problem
Banks and fintechs apply the same authentication friction to everyone (always OTP, always
biometrics), which hurts conversion and burns money on SMS/WhatsApp/biometric calls, or they cut
friction and lose to fraud. Meanwhile the platform cost lands on a single cost center, hiding who
actually drives it.

## The solution
```
event (login | pix | credit | profile_change)
  → parallel enrichment (device, bureau, behavior) with per-provider timeouts
  → risk score + reason codes
  → versioned policy engine
  → allow | step-up(factor) | deny | manual review
  → cheapest factor that meets the required assurance level
  → audit trail + cost event (attributed to the consumer) + feedback to the lake
```
- **Deterministic, auditable decision path** (p95 < 300 ms). No LLM in the critical path ([ADR-0002](docs/architecture/adr/0002-no-llm-in-critical-path.md)).
- **LLM agents out-of-band** (LangGraph + Claude): decision explanations, case review, policy optimization, pattern investigation.
- **FinOps built in**: per-attempt cost frozen with price version, showback by cost center × factor ([ADR-0003](docs/architecture/adr/0003-cost-attribution.md)).

## Documentation
| | |
|---|---|
| Product | [PRD](docs/product/PRD.md) · [Roadmap](docs/product/roadmap.md) · [Metrics](docs/product/metrics.md) |
| Architecture | [Overview](docs/architecture/overview.md) · [Data model](docs/architecture/data-model.md) · [ADRs](docs/architecture/adr/) |
| AI-assisted dev | [Development log](docs/ai-development-log.md) · [CLAUDE.md](CLAUDE.md) |

## Stack
FastAPI · Python 3.12 · PostgreSQL · Redis · LangGraph + Claude (behind an `LLMProvider` port) ·
DuckDB/Parquet (lake in the prototype) · Next.js (Phase 4) · Langfuse · Docker · GitHub Actions

## Quick start
```bash
cp .env.example .env
make up                    # API + Postgres + Redis
curl localhost:8000/health
make install lint type test
make test-integration      # needs Postgres + Redis (make up)
make lake                  # SYNTHETIC lake in data/lake (Parquet, ~17 s, git-ignored)
make lake-export           # append the orchestrator's decisions and costs to the lake
make features              # behavioral features from the lake into Redis (features-v2)
make backtest              # compare scorer+policy candidates on the labeled lake
python -m orchestrator.cli lake query "SELECT outcome, count(*) FROM decisions GROUP BY 1"
```

### See it on a screen
With `make up`, open **http://localhost:8000/inspect**. It is local only and has no
authentication (ADR-0007). Run the demo scenarios with one click, answer the step-up challenges
(send the code, answer right or wrong with the demo values), and see each decision with its
reason codes and shadow-policy result, the month's budget per cost center, spend by category,
decisions by outcome, the cost per cost center and whether the audit chain is intact. The
Agents section lists the agent runs (status, LLM calls, tokens, cost) with their steps and
proposals, and the LLM spend by agent and cost center.

![Inspection page](docs/assets/inspect-page.png)

### Operator dashboard
![Operator dashboard walkthrough: analyst queue, search by CPF, case, trace, policies, FinOps showback](docs/assets/demo.gif)

`make up` also starts the dashboard, in Portuguese or English (switch at the top right):
- FinOps: <http://localhost:3100>
- Fraud analyst: <http://localhost:3101>

Each instance acts with one operator key held on its server (SYNTHETIC demo keys by default).
There is no login in v0.1, so keep it on a private network (ADR-0040). For development:
`make web-install`, then `AAO_OPERATOR_KEY=<key> make web-dev` (port 3100, API at
`AAO_API_URL`, default `http://localhost:8000`). In Portuguese: [demo.pt-BR.gif](docs/assets/demo.pt-BR.gif). `make demo-gif` rebuilds both
from a scripted walkthrough against the mock API (SYNTHETIC data and a SYNTHETIC CPF; needs
ffmpeg), in the light theme; for the dark one, `DEMO_VARIANTS="en-US:dark pt-BR:dark" make demo-gif`.

### Orla, the simulated bank app
![Orla app and operator dashboard: login on a new phone, a Pix with a routine check, the demo panel's new_wifi, a WhatsApp code, a held Pix, the decision's app signals and the release](docs/assets/orla-demo.gif)

**Orla** is a fictitious bank (ADR-0052): a React Native + Expo app ([`mobile/`](mobile/README.md))
and its backend ([`bank/`](bank/README.md)), which calls the orchestrator. Everything in it is
SYNTHETIC. The video (85 s) shows a login on a new phone with a face check, Pix with a password,
a code and a hold for review, and the same events in the dashboard, marked DEMO.
Full video: [orla-demo.mp4](docs/assets/orla-demo.mp4). In Portuguese:
[orla-demo.pt-BR.mp4](docs/assets/orla-demo.pt-BR.mp4) and
[orla-demo.pt-BR.gif](docs/assets/orla-demo.pt-BR.gif).

A second video runs the demo panel's `sim_swap` scenario instead: the carrier reports a SIM
swapped 1 day ago, so the same R$ 1,500.00 Pix asks for a face check instead of a WhatsApp code,
and the trace shows the SIM check ruling SMS and WhatsApp out (`SIM_CHANGED_RECENTLY`):
[orla-demo-simswap.mp4](docs/assets/orla-demo-simswap.mp4), in Portuguese
[orla-demo-simswap.pt-BR.mp4](docs/assets/orla-demo-simswap.pt-BR.mp4).

`make demo-video` records all four again, headless, on a real local stack in memory mode (the app
runs as an Expo web export, a recording target only). It needs: a Python with the orchestrator
and the bank installed (`make install`, `make bank-install`), given as
`DEMO_PYTHON=<path to that python>`; `make mobile-install` and `make web-install`; Playwright's
Chromium (`cd web && npx playwright install chromium`); ffmpeg; and ports 8910-8950 free on
127.0.0.1. One variant or language: `DEMO_VIDEOS=sim_swap DEMO_LOCALES=pt-BR make demo-video`.

### Run a release (self-hosted)
Each version tag publishes the API and dashboard images to GitHub Container Registry
(ADR-0050). Run them with `deploy/compose.yml`: no demo keys, no database ports, secrets in
`deploy/.env`. Steps, upgrades and backups: [self-hosting runbook](docs/runbooks/self-hosting.md).
```bash
cp deploy/.env.example deploy/.env   # set AAO_VERSION and POSTGRES_PASSWORD
docker compose -f deploy/compose.yml --env-file deploy/.env up -d --wait
```

### Operators (dashboard keys)
People who use the dashboard have their own keys, separate from consumer keys, each with one
role: `analyst` (review queue) or `finops` (spend of every cost center). See ADR-0038.
```bash
python -m orchestrator.cli operators create --operator ana --role analyst --approved-by po
OP_KEY=aaop_demofinops_demo-finops-synthetic-not-secret-0000   # public, SYNTHETIC, local only
curl localhost:8000/ops/me -H "Authorization: Bearer $OP_KEY"
curl 'localhost:8000/ops/showback?format=csv' -H "Authorization: Bearer $OP_KEY"
```
Analysts (`aaop_demoanalyst_demo-analyst-synthetic-not-secret-000`) use `GET /ops/reviews`,
`GET /ops/reviews/{event_id}`, `POST .../opinion` and `POST .../verdict` (both with an
`Idempotency-Key`). The agent suggests; the analyst decides (ADR-0039).

### Try a decision
Money is sent as a string. Consumers are synthetic (`cards-app`, `pix-app`, `registry-app`,
and `bank-app`, the simulated bank app of Phase 5).
The API key decides which consumer is calling. The demo keys are public and SYNTHETIC
(`src/orchestrator/adapters/demo_profiles.py`). They are accepted only locally
(`AAO_ENVIRONMENT=local`). Real keys come from
`python -m orchestrator.cli apikeys create --consumer <id> --approved-by <name>`.
```bash
DEMO_KEY=aao_demopix0_demo-pix-app-synthetic-not-secret-00   # public, SYNTHETIC
curl -X POST localhost:8000/v1/decisions -H "Authorization: Bearer $DEMO_KEY" \
  -H 'Idempotency-Key: demo-1' -H 'Content-Type: application/json' \
  -d '{"event_id":"8c2d6c64-2b8f-4a1b-9a57-2f3b6f0a1c11",
       "cost_center":"CC-3300","business_unit":"payments","use_case":"pix","channel":"app",
       "subject_id":"subj-42","device_id":"dev-42","value_brl":"2500.00",
       "timestamp":"2026-12-15T12:00:00Z"}'
# → {"outcome":"step_up","required_assurance":"substantial","selected_factor":"otp_whatsapp",
#    "reason_codes":["HIGH_VALUE_TRANSACTION"],"enrichment_cost_brl":"0.4300",
#    "estimated_factor_cost_brl":"0.0526","estimated_total_cost_brl":"0.4826", ...}
```

### Provider SLAs and the latency budget
Each provider service has a versioned contract in `src/orchestrator/catalogs/slas`
(SYNTHETIC: availability, p95/p99, factor success rate, service credits). Each call's timeout
is its provider's contracted p99. At startup, the decision's sequential stages (enrichment,
Pix window, SIM check, face enrollment, shadow policy, a reserve) must fit the 300 ms budget,
or the process refuses to start (ADR-0030). Settings such as `AAO_PROVIDER_TIMEOUT_MS` are
optional overrides, checked against the same budget.

`make sla-report` measures each provider per month against its contract from the lake
(availability, p95/p99, timeouts, factor success). It lists breaches and estimates the service
credits to claim. It only reports: add `--fail-on-breach` to exit with code 2 for an alert.
`make load-check` sends 1000 SYNTHETIC decisions through simulators calibrated on the
contracts (`AAO_SIM_LATENCY_PROFILE=sla`) and checks the p95 against the budget. See the
runbook `docs/runbooks/provider-slas.md`.
```bash
python -m orchestrator.cli providers sla-report --lake data/lake --month 2026-12 --json sla.json
```

### Change the policy (draft → shadow → active)
Policies are versioned files in `src/orchestrator/catalogs/policies` and are immutable once
registered. `make up` registers them and activates `policy-v1`. A shadow version is evaluated on
every decision, but its result goes only to the audit trail. Rollback means activating the
previous version again. `policy-v3` (ADR-0024) is registered as a draft: on login, a
bureau-only outage no longer degrades the decision. `policy-v4` (ADR-0026) adds a carrier SIM
check before any OTP: a SIM change in the last 7 days, or no answer, rules OTP out. It also asks
for face on every profile change (ADR-0027): no enrolled face goes to manual review, and a face
that fails all attempts suspends OTP for the customer until they pass a face challenge or an
analyst lifts it (`python -m orchestrator.cli otp restore <subject_id> --by <analyst>`). And a
Pix from an account under 30 days that takes its 24 h Pix total over R$ 3,000 goes to manual
review (ADR-0028; the rolling counter is in Redis with `AAO_IDEMPOTENCY_BACKEND=redis`).
`policy-v5` (ADR-0031, draft, to be measured in shadow first) asks for face instead of manual
review on a credit request when the customer's face was checked against the bureau, and a
selfie checked against the face bureau, instead of manual review, for a profile change by a
customer without an enrolled face (a pass enrolls the face). Shadow and activation, with the
extra gates it needs: [`docs/runbooks/shadow-policy-v5.md`](docs/runbooks/shadow-policy-v5.md).
```bash
python -m orchestrator.cli policies shadow policy-v2 --approved-by risk-team
python -m orchestrator.cli policies activate policy-v2 --approved-by po   # v1 is retired
python -m orchestrator.cli policies activate policy-v1 --approved-by po   # rollback
python -m orchestrator.cli policies list      # or: policies history
```

### Customer CPF (optional)
A decision may carry the customer's CPF in `customer_document` (`"123.456.789-09"` or digits),
so analysts can find the customer's cases by CPF. It is checked by its check digits, never
enters the decision or the audit trail, and is stored only sealed (AES-256-GCM) with a blind
index (HMAC-SHA256); people only ever see it masked, `***.456.789-**` (ADR-0051). Locally,
fixed SYNTHETIC keys are used; any other environment needs `AAO_PII_ENCRYPTION_KEYS` and
`AAO_PII_INDEX_KEY` (`python -m orchestrator.cli pii-key` prints a new key).

### App signals (Phase 5)
A bank app's backend may add `app_signals` (`app-signals-v1`, ADR-0052) to a decision: typing
and touch cadence, a 5-character geohash, a salted Wi-Fi hash and device facts, all derived on
the phone. Raw coordinates, SSIDs, IPs and keystrokes are rejected (`422 INVALID_APP_SIGNALS`,
which never echoes values). The geohash becomes `location` (0.1°) and the Wi-Fi hash becomes
`network_id` (`wifi:<hash>`); sending those directly as well is `422 CONFLICTING_CONTEXT`.
Signals collected more than 5 minutes before the event are refused. The active decision does
not change: the audit keeps only `source` and the demo `scenario`, and demo scenario events
are never learned from. The synthetic consumer `bank-app` (`CC-5500`, `demo = true`) calls
with the public demo key `aao_demobank0_demo-bank-app-synthetic-not-secret-000`. Field
meanings: `docs/architecture/data-model.md`.

### Scorer v2/v3 in shadow
`rules-v2` adds behavioral features (velocity, devices per subject, Pix bursts, device farms) to
the v1 rules. `rules-v3`, the shadow scorer since ADR-0023, also lowers the score of a login in
a habitual context: a device bound for 30+ days, a known network and a usual place. For that,
send the optional `network_id` (a pseudonymous network fingerprint, never an IP) and `location`
(`{"lat": -23.55, "lon": -46.63}`, rounded to 0.1°) with the decision. The shadow scorer never
decides: its score and the outcome it would lead to go to the audit trail, the lake and
`/inspect` only (ADR-0016). Turn it on with features in Redis:
```bash
make features                                    # load features-v2 into Redis
AAO_SHADOW_SCORING=true make run                 # or set it in .env
python -m orchestrator.cli lake query "SELECT shadow_score_diverges, count(*) FROM decisions GROUP BY 1"
```
A shadow **policy** (`policies shadow <version>`) runs the full decision path without side
effects (ADR-0029); each decision row says how it diverges from the active one:
```bash
python -m orchestrator.cli lake query "SELECT use_case, shadow_divergence_kind, count(*) FROM decisions GROUP BY ALL"
```
After at least 14 days, the shadow report checks the promotion criteria (ADR-0029; step by
step in [`docs/runbooks/shadow-policy-v4.md`](docs/runbooks/shadow-policy-v4.md)):
```bash
python -m orchestrator.cli lake export --out data/lake-prod
python -m orchestrator.cli policies shadow-report --lake data/lake-prod --review-capacity 40
```

### Backtest
Replays the labeled SYNTHETIC lake through scorer + policy candidates with the same decision code
as the API, features recomputed point in time. Compares fraud caught, friction on legitimate
users and cost, overall, per use case and per attack scenario (ADR-0017). Reports:
[`rules-v2`](docs/backtests/2026-12-16-rules-v2.md),
[`rules-v3` (habitual context)](docs/backtests/2026-12-16-rules-v3.md),
[attack x factor matrix](docs/backtests/2026-12-16-attack-matrix.md),
[SIM check](docs/backtests/2026-12-16-sim-check.md),
[face on profile change](docs/backtests/2026-12-16-profile-change-face.md),
[new-account Pix limit](docs/backtests/2026-12-16-new-account-pix-limit.md),
[face bureau, `policy-v5`](docs/backtests/2026-12-17-face-bureau.md). A fraud counts as
*stopped* only when it is denied, reviewed or stepped up with a factor that resists the attack
(ADR-0025); a step-up with a factor the attacker defeats is only *challenged*. Matrix v2
(ADR-0031, the default) counts a face as resisting credit abuse when the account was opened
after the face bureau went live: `--face-bureau-since 2026-09-17` sets a counterfactual go-live.
```bash
make backtest                     # rules-v1/v2/v3 on policy-v1, rules-v3 on policy-v3 and v4
python -m orchestrator.cli backtest --candidate rules-v2:policy-v1 --candidate rules-v2:policy-v2 \
  --refresh-hours 1 --json /tmp/report.json
```

### LLM calls (out of the decision path)
Agents call models only through `LlmGateway` (ADR-0018). Text goes through `mask()`, which
replaces CPF, CNPJ, e-mail, card, phone, CEP and long numbers. Each call is billed to the
caller's cost center (`risk-platform`, CC-9100, for scheduled runs) and audited without the
prompt text. Tests and CI use `FakeLlm`. Real calls run only on your machine, with credentials
from the Anthropic CLI or an API key in your environment, never in the repository:
```bash
ant auth login        # or: export ANTHROPIC_API_KEY=...
```

Agents (ADR-0019) are LangGraph graphs run by `AgentRunner`. Each run has limits on LLM calls,
tokens, cost and tool calls; its tools are read-only and never see the lake's `label_*`
columns. A run is recorded once, with its proposals, in the append-only tables `agent_run` and
`agent_proposal`. A proposal changes nothing until a human approves it.

### Decision explanations (internal)
`GET /v1/decisions/{event_id}/explanation` explains the caller's latest recorded decision for an
event to analysts and support (ADR-0020). It covers every reason code of the decision and no
other, and it never re-evaluates or changes the decision. The first request runs the explainer
agent and is billed to the caller. Later requests return the stored explanation (`cached: true`)
at no cost. `AAO_LLM_BACKEND` selects the model:
- `off` (default): the endpoint answers 503.
- `fake`: a deterministic text from the reason-code glossary, used in the demo and CI.
- `anthropic`: a real model, using your local credentials.

```bash
DEMO_KEY=aao_democards_demo-cards-app-synthetic-not-secret   # public, SYNTHETIC
EVENT=$(uuidgen)
curl -s localhost:8000/v1/decisions -H "Authorization: Bearer $DEMO_KEY" \
  -H "Idempotency-Key: $EVENT" -H 'Content-Type: application/json' \
  -d "{\"event_id\":\"$EVENT\",\"cost_center\":\"CC-4120\",\"business_unit\":\"cards\",
       \"use_case\":\"login\",\"channel\":\"app\",\"subject_id\":\"subj-synthetic-0001\",
       \"device_id\":\"dev-demo-emulator\",\"timestamp\":\"2026-12-15T12:00:00Z\"}"
curl -s localhost:8000/v1/decisions/$EVENT/explanation -H "Authorization: Bearer $DEMO_KEY"
```

### Manual review (human in the loop)
Decisions that end in `manual_review` wait in a queue until a person records a verdict
(ADR-0021). The case-review agent only suggests an opinion with evidence. Its cost goes to the
internal `risk-platform` cost center. The verdict is final and append-only, and it becomes a
label (`label_verdict` in the lake, never visible to agents).
```bash
python -m orchestrator.cli review queue
python -m orchestrator.cli review suggest <event_id> --by analyst-01 --lake data/lake
python -m orchestrator.cli review decide <event_id> --verdict fraud --by analyst-01 --notes "..."
```
A Pix held for review has a deadline: 30 minutes by day (06:00-20:00 Brasília) and 60 at
night (ADR-0034). The queue lists live deadlines first. With no verdict by the deadline the Pix
is denied (`PIX_REVIEW_EXPIRED`); a later verdict is recorded as `late` but does not release
it. The consumer that sent the Pix follows it at `GET /v1/decisions/{event_id}/review`
(`pending`, `released`, `denied` or `expired`). To size the queue, replay the lake:
```bash
python -m orchestrator.cli review-load --days 90 --handle-minutes 10 --service-level 0.95
```

### Policy optimizer (drafts only)
The policy optimizer agent proposes new score bands for one use case, backtests them against
the current policy and, if fraud interception does not drop, registers the candidate as a
**draft** (ADR-0022). The change is bounded and never weaker than the security floor. The
agent never shadows or activates a policy: a person reviews the draft and promotes it.
```bash
python -m orchestrator.cli policies optimize --use-case login --by analyst-01 --lake data/lake
python -m orchestrator.cli policies shadow <draft-version> --approved-by analyst-01
```

### Pattern investigator (reports only)
Fixed detectors look for abuse groups in one use case of the lake: devices or networks shared
by many customers, Pix bursts, young accounts moving a lot of money, and days with a spike of a
risk signal (ADR-0035). They never read the labels. The investigator agent then writes
hypotheses that must cite those findings. The report is a proposal: it changes nothing.
```bash
python -m orchestrator.cli patterns scan --use-case pix --lake data/lake          # no model
python -m orchestrator.cli patterns investigate --use-case pix --by analyst-01 --lake data/lake
```

### LLM tracing (optional)
Every LLM call can be traced to a self-hosted Langfuse for debugging prompts: one trace per
agent run, masked text only, kept 30 days (ADR-0037). Off by default; the decision path is
never traced.
```bash
make up-tracing      # the stack plus Langfuse on http://localhost:3000 (local SYNTHETIC login)
# uncomment the AAO_LANGFUSE_* lines in .env, then: docker compose up -d api
make trace-purge     # daily: delete traces older than 30 days
```

### Agent evals
The agents' output is measured offline, never in unit tests (ADR-0036): a seeded SYNTHETIC lake,
the active rules replayed over it, and one evaluator per agent. Runs by hand only, with your own
credential and a cap of US$ 5 per run; personal data or labels sent to the model, or a proposal
below the security floor, fail the run. See [evals/README.md](evals/README.md).
```bash
make eval-fake   # template LLM, free
make eval        # real model (ant auth login, or ANTHROPIC_API_KEY)
```

### Budgets
Each cost center has a monthly budget: the sum of `monthly_budget_brl` of its active consumers
(consumer registry). Months follow Brasília time. When month-to-date spend reaches 80% and then
100%, an alert is stored once (`budget_alert`) and logged as a warning; cost events past the
budget are flagged `over_budget`, and each audit entry carries a `budget` section. Reaching the
budget **never changes a decision**: no factor is downgraded and no request is refused.

### Showback
`GET /v1/showback?period=YYYY-MM` returns what the caller's cost center spent in a month: the
budget, the spend, the percentage used, the alerts and one line for each combination of consumer,
use case, item and price version. The API key decides the cost center, so a consumer never sees
another cost center's spend. Add `format=csv` to get the same lines as a spreadsheet.
```bash
DEMO_KEY=aao_democards_demo-cards-app-synthetic-not-secret   # public, SYNTHETIC
curl -s 'localhost:8000/v1/showback?format=csv' -H "Authorization: Bearer $DEMO_KEY"
```

## Roadmap
Phase 0 foundation → 1 decision engine + simulators (done) → 2 factors, policies, budgets (done) →
3 lake + agents + evals (done) → 4 dashboard + deploy. Details in [roadmap](docs/product/roadmap.md).

## License
MIT
