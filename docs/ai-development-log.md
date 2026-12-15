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

## Where the AI got it wrong (fill as it happens)
- _example: agent proposed float for money → rule 'Decimal only' added to CLAUDE.md_
