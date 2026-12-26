# Operator dashboard (`web/`)
A Next.js app for FinOps and fraud analysts over the orchestrator's operator API (`/ops`). See
ADR-0038 (operator keys), ADR-0039 (API) and ADR-0040 (this app).

- **BFF:** pages call the API from the server (`src/lib/ops.ts`, `server-only`). The operator
  key comes from `AAO_OPERATOR_KEY` and never reaches the browser.
- **Languages:** pt-BR and en-US, switched at the top right. Each text goes in both
  `src/i18n/pt-BR.ts` and `src/i18n/en-US.ts`; the typecheck fails if one is missing.
- **One role per instance:** the key decides whether it is a FinOps or an analyst dashboard.

| Variable | Default | Meaning |
|---|---|---|
| `AAO_OPERATOR_KEY` | (required) | Operator key (`aaop_...`), server side only |
| `AAO_API_URL` | `http://localhost:8000` | Orchestrator API |
| `AAO_API_TIMEOUT_MS` | `5000` | Timeout per API call |

```bash
npm ci
AAO_OPERATOR_KEY=aaop_demofinops_demo-finops-synthetic-not-secret-0000 npm run dev  # :3100
npm run check   # lint, typecheck, tests
npm run build
npm run e2e     # guided tours in Chromium, against a mock operator API (after the build)
npm run demo-gif  # records demo/walkthrough.spec.ts in en-US and pt-BR -> ../docs/assets/demo*.gif
                  # (after the build; needs ffmpeg; DEMO_VARIANTS="en-US:light" for others)
```

**Design system** (ADR-0042): use the tokens of `src/app/globals.css`, never raw colours;
each hue has one meaning (blue action, amber deadline, red fraud or over budget, green ok,
lilac for what an agent wrote). Themes: dark (default), light and system, in the cookie
`aao_theme`. The sidebar lives in the root layout; a page starts with `<PageBar>` (breadcrumb
and the tour button).

**Palette and shortcuts** (ADR-0043): ⌘K / Ctrl+K and `?`. Key mapping in
`src/shortcuts/keys.ts`; a page marks what a key presses with `data-hotkey`. A shortcut never
records a verdict.

**CPF search** (ADR-0051): for the analyst, the palette takes a CPF or a case id.
- `src/lib/cpf.ts` masks the digits as they are typed.
- `src/lib/search.ts` calls `POST /ops/search` on the server, and the API audits every CPF
  search.
- Only the masked CPF reaches the browser. The case page shows it as a chip.
- Tests use `SYNTHETIC_CPF` from `test/fixtures.ts`. Never use a real CPF.

**Case desk** (ADR-0044): `/reviews/{id}` is the queue rail, the held Pix's live clock, the
score breakdown, the customer's history, the agent's opinion and the verdict. The case opens
even if the queue or the history cannot be read. A verdict is recorded only from the
confirmation dialog (⌘/Ctrl+Enter or the button opens it); "next case" is on by default.

**Decisions** (ADR-0045): `/decisions` (both roles, `g d`) searches every decision; the
filters live in the URL and are checked against the API's patterns before any call.
`/decisions/{id}` is the trace: stage times as a timeline, then each step with its cost events.
Events from the bank app's demo panel carry a "DEMO · <scenario>" badge in the list, the trace
and the case, the list filters by origin (app, demo scenario, other), and the trace has an "App
signals" section with audited facts only, never a signal value (ADR-0052, 5.8).

**Overview** (ADR-0046): the home page of each role opens on its dashboard, above the role's
shortcuts. Analysts see the queue (urgent and passed deadlines), the week's verdicts and the
agreement with the agent, and the next cases. FinOps sees the North Star (secured
authentications per BRL), the month against the budget with its pace and projection, spend
per day and the cost centers closest to their budget. Charts use the validated categorical
palette (`--series-1..4`), keep each outcome's color fixed, and put every number in a table too.

**Cost explorer** (ADR-0047): `/showback` opens on the month day by day, stacked by category;
each cost center's straight-line forecast with its overrun said in words (passed on a day,
will pass on a day, within, no budget); and the cost per billed item with its average per use.
If the explorer does not answer, the showback below still shows and says so.

**Policies** (ADR-0048): `/policies` (both roles, `g p`) shows the policies in force, read-only.
Per use case, the score bands as one 0–100 ribbon with the security floor applied (the table
view marks each range the floor made stricter), the floor, the fail-safe and the high-value
rules; then the policy-wide rules in words. With a shadow version, what activating it would
change: score ranges, settings and rules. Registering, shadowing and activating stay in the CLI.

**Guided tour** (ADR-0041): each screen has a tour per role, defined in `src/tour/tours.ts`.
Its steps point at `data-tour` markers; the unit tests fail if a marker is missing. When a
tour's content changes, bump `TOUR_VERSION` so everyone sees it once more.
Tours are at version 2 (ADR-0049). Home, reviews, case, showback, decisions, trace and
policies each have one; every screen has a "How it works" panel.

**Accessibility** (ADR-0049): `e2e/a11y.spec.ts` runs axe-core (WCAG 2.2 A and AA) on every
screen of each role, in both themes, with the table views open; any violation fails CI. A table
that scrolls sideways goes in `TableWrap`, so a keyboard can reach it.
