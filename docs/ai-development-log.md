# AI Development Log

How this project is built with AI agents under human product ownership. Updated as we go.

## Operating model
| Role | Responsibility |
|---|---|
| **Human (product owner)** | Problem framing, PRD, business rules, trade-offs, ADR approval, review of every PR |
| **Claude (chat)** | Architecture exploration, drafting PRD/ADRs, scaffolding |
| **Coding agent** (Claude Code / Cursor) | Implementation from specs, tests, refactors guided by `CLAUDE.md` |
| **Role agents** (from Phase 5; `.claude/agents/`) | Mobile design, copy, backend, mobile, QA, social media and LinkedIn, each in its own role, coordinated by the main session ([team](team/README.md)) |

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
| 2026-12-15 | 2 | Agent proposed a 12-step Phase 2 plan with six open business questions (A–F: billing moments, attempt limits, budget behavior, how catalogs change, API auth, charts). The PO answered them before any code | Asking the business questions as a numbered list with a default per item made approval fast and kept the rules out of the agent's hands |
| 2026-12-15 | 2 | A price file under `src/orchestrator/data/` passed locally but failed CI: the repo's `.gitignore` rule `data/` (meant for the lake) excluded it from git and from the wheel | Local green is not enough when files are new: check `git status`/`git check-ignore` and the wheel contents. Catalog files now live in `catalogs/` |
| 2026-12-15 | 2 | Concurrency tests against real Postgres (parallel activations, parallel cost writes) proved the advisory-lock design: one active policy, exactly two budget alerts for 20 parallel writes | Invariants like "exactly one" or "once per month" need a concurrent test against the real database, not just unit tests |
| 2026-12-16 | 2 | gitleaks flagged a `curl … -H 'Authorization: Bearer …'` README example with the public demo key; the step 7 example had the same pattern but passed because CI scans only the PR's commits | Write examples that pass a full scan (key in a variable). For a known false positive in history, use a fingerprint in `.gitleaksignore`, never a global allowlist |
| 2026-12-16 | 2 | An automated code review of the whole Phase 2 stack, run before merging at the PO's request, found 5 real bugs that 430 unit and 61 integration tests had missed: concurrency (two requests billing the provider once each), a schema constraint that turned a retry into a 500, an unchecked inactive consumer, backdated prices, and a per-write monthly SUM under a global lock | Tests prove what the author thought of. A review pass that asks "who else calls this, what if it runs twice at once, what if the value is in the past" finds the rest. Fixes went into one follow-up PR with a test per finding |
| 2026-12-16 | 2 | Every step was checked end to end on real Postgres + Redis and in a browser (Playwright) before its PR, in addition to unit and integration tests | The browser runs caught UI issues (wrapping buttons, unrounded axis ticks) that tests cannot see |
| 2026-12-16 | 3 | Agent proposed a 13-step Phase 3 plan with 10 business questions (model, credentials, who pays for LLM calls, budget behavior, audience of explanations, shadow scorer, lake size, labels, approval UI, tracing/retention). The PO approved all defaults | Same format as Phase 2: a default per question keeps approval to one message |
| 2026-12-16 | 3 | Materializing features on the default synthetic lake showed a "legitimate" subject with 15,000 events and 286 devices: the step 1 generator used an uncapped Pareto activity weight. Fixed as `synthetic-lake-v2` | Synthetic data needs its own sanity checks; computing real aggregates over it (not just row-level tests) is what exposes unrealistic tails |
| 2026-12-16 | 3 | The feature test recomputes every feature in plain Python. Its first run failed on the 95th percentile: DuckDB's `quantile_disc` uses nearest rank, not `floor((n-1)q)` | An independent reference implementation catches definition mismatches that example-based tests would encode wrongly |
| 2026-12-22 | 4→5 | v0.1.0 released after 26 stacked PRs. This session could merge PRs but not create tags, so the PO published the release from github.com. The workflow then had to update an existing release instead of creating it, and the first image build hit a registry rate limit (429), fixed by re-running the job | Know which steps only a human can do and design the release for them. A failed external download is retried, not "fixed" |
| 2026-12-22 | 5 | The PO turned the single coding agent into a team of role agents (design, copy, backend, mobile, QA, social media, LinkedIn) for the simulated bank app | Roles with written boundaries (what each may write, what it must never do: invent rules, post, merge) keep a multi-agent setup reviewable |

## Where the AI got it wrong (fill as it happens)
- _example: agent proposed float for money → rule 'Decimal only' added to CLAUDE.md_
- Phase 1: the agent's first audit hash used the raw timestamp offset. Fixed by normalizing to UTC (see the log entry above).
- Phase 1: the agent picked defaults for business rules that the product owner must confirm, listed in each PR: Pix floor `LOW` (no frictionless Pix; **confirmed by the PO**), billing provider timeouts (**PO: bill only effective results**), factor cost estimate at decision time (**PO: added**), and the synthetic weights and thresholds.
- Phase 2: the agent assumed two budget rules that the PO did not state: a cost center's budget is the sum of its active consumers' budgets, and months follow Brasília time. They are listed in ADR-0012. **Both confirmed by the PO on 2026-12-16**, together with "an event decided again with a new idempotency key opens a new challenge" (ADR-0008).
- Phase 2: the agent shipped the 5 bugs above in PRs #16–#22; the code review caught them before merge.
- Phase 2: the agent first put catalog files in a git-ignored folder (see the log). It also wrote a README example that gitleaks flags (see the log).
- Phase 3: the step 1 generator produced an unrealistic heavy user (uncapped activity weight); caught in step 3 and fixed as `synthetic-lake-v2`.
