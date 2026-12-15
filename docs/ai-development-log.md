# AI Development Log

How this project is built with AI agents under human product ownership. Updated as we go.

## Operating model
| Role | Responsibility |
|---|---|
| **Human (product owner)** | Problem framing, PRD, business rules, trade-offs, ADR approval, review of every PR |
| **Claude (chat)** | Architecture exploration, drafting PRD/ADRs, scaffolding |
| **Coding agent** (Claude Code / Cursor) | Implementation from specs, tests, refactors guided by `CLAUDE.md` |

## Workflow
1. Write the spec (PRD item / issue with acceptance criteria) **before** prompting for code.
2. Agent implements in a branch; tests first when possible.
3. Human reviews the diff, runs CI, checks architecture rules in `CLAUDE.md`.
4. Decisions that change architecture are recorded as ADRs.

## Log
| Date | Phase | What happened | Lesson |
|---|---|---|---|
| 2026-12-15 | 0 | Scaffolded repo, docs and ADRs from a domain brief | Deciding "no LLM in critical path" up-front prevented an expensive design mistake |
| 2026-12-15 | 1 | Agent proposed a 12-step plan; the product owner approved it with defaults (synthetic thresholds, stacked PRs, persistence in Phase 1) | A plan in small PRs, with explicit "decisions for the product owner" in each PR, kept the business rules visible instead of buried in code |
| 2026-12-15 | 1 | Integration tests against real Postgres caught an audit-hash bug that unit tests missed: `timestamptz` returns UTC, so a hash computed with a `-03:00` offset no longer verified | Hash canonical forms must be normalized (timezone, key order). Keep at least one real-database test for anything that hashes stored data |

## Where the AI got it wrong (fill as it happens)
- _example: agent proposed float for money → rule 'Decimal only' added to CLAUDE.md_
- Phase 1: the agent's first audit hash used the raw timestamp offset. Fixed by normalizing to UTC (see the log entry above).
- Phase 1: the agent picked defaults for business rules that the product owner must confirm, listed in each PR: Pix floor `LOW` (no frictionless Pix; **confirmed by the PO**), billing provider timeouts (**PO: bill only effective results**), factor cost estimate at decision time (**PO: added**), and the synthetic weights and thresholds.
