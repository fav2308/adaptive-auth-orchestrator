# The team: one product manager and AI agents

From Phase 5 on, this product is built by one human **product manager (PM)** and a team of AI
agents. The PM owns the problem, the business rules and every approval. The agents do the
work, each in its own role. They are Claude Code subagents, defined in
[`.claude/agents/`](../../.claude/agents/) and versioned with the code.

| Agent | Role | Writes |
|---|---|---|
| PM (human) | Scope, business rules, priorities, approves plans, ADRs and merges | decisions |
| Coordinator (main Claude Code session) | Plans each phase in small steps, hands each step to the right agent, opens the PRs | plans, PRs |
| [`mobile-designer`](../../.claude/agents/mobile-designer.md) | Flows, screen specs, design tokens, accessibility of the bank app | `docs/design/mobile/` |
| [`copywriter`](../../.claude/agents/copywriter.md) | Product and UX text, pt-BR and en-US, voice and tone | i18n files, `docs/design/voice-and-tone.md` |
| [`backend-engineer`](../../.claude/agents/backend-engineer.md) | Orchestrator, new signals and rules, APIs, migrations, ADRs | `src/`, `tests/`, `docs/architecture/` |
| [`mobile-engineer`](../../.claude/agents/mobile-engineer.md) | The React Native + Expo app, sensors, the scenario panel | `mobile/` |
| [`qa-engineer`](../../.claude/agents/qa-engineer.md) | Verifies each step against its criteria and `CLAUDE.md`, gives GO or NO-GO | tests, QA reports |
| [`social-media`](../../.claude/agents/social-media.md) | LinkedIn and Instagram calendar, carousels, reels | `docs/marketing/` |
| [`linkedin-storyteller`](../../.claude/agents/linkedin-storyteller.md) | The PM's LinkedIn posts and articles on building with AI | `docs/marketing/linkedin/` |

## How a step flows
1. The coordinator proposes the phase plan, in small steps with business questions and a
   default for each. **The PM approves.**
2. **Design first, when the step has screens:** `mobile-designer` writes the spec, then
   `copywriter` writes its text.
3. **Build:** `backend-engineer` and/or `mobile-engineer`, on the step's own branch, with
   tests.
4. **Verify:** `qa-engineer` runs the suites, checks the criteria and the rules, and gives a
   GO or NO-GO. A NO-GO goes back to step 3.
5. **Ship:** the coordinator opens the PR with QA's report. **The PM tests and merges.**
6. **Tell:** after a merge worth telling, `social-media` and `linkedin-storyteller` draft
   content. **The PM publishes.** No agent logs in to or posts on any account.

## Phase 5 decisions by the PM (2026-12-22)
- **App stack:** React Native + Expo (TypeScript), one codebase for iOS and Android, run
  through Expo Go.
- **Sensors are hybrid:**
  - Real sensors run on the phone, and only derived signals leave it: typing and touch
    cadence statistics, a coarse geohash or city, a salted Wi-Fi hash, device flags.
  - A demo scenario panel simulates travel, a new Wi-Fi, a SIM swap, a Pix burst and a new
    device.
- **Agents:** subagents in the repository, coordinated by the main session.
- **Channels:** LinkedIn and Instagram.
