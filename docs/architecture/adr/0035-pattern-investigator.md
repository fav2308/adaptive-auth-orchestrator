# ADR-0035: Pattern investigator: fixed detectors find, the model only explains
**Status:** Accepted · **Date:** 2026-12-17

## Context
Phase 3 planned four out-of-band agents (ADR-0019): explainer (ADR-0020), case review
(ADR-0021), policy optimizer (ADR-0022) and a pattern investigator. Abuse that the score does
not see one event at a time shows up as **groups**: one device or network used by many
customers (credit abuse farms), a burst of Pix from one account (mule accounts), young accounts
that move a lot of money, or a day with a spike of a risk signal (an attack wave). An analyst
needs those groups found and read, without the model reaching the ground truth or inventing
evidence.

## Decision
1. **Deterministic detectors find; the model does not search.** Five fixed DuckDB queries
   over `auth_events` of one use case and a window (`adapters/pattern_scan_duckdb.py`):
   - `shared_device`: a device used by `device_subjects` (5) or more customers;
   - `shared_network`: the same, for networks (5);
   - `pix_burst` (Pix only): `burst_pix` (5) or more Pix from one customer within
     `burst_minutes` (60);
   - `new_account_pix` (Pix only): accounts younger than 30 days that moved R$ 5,000 or more;
   - `signal_spike`: days whose count of a risk signal (emulator, root, SIM change within 1
     day, location mismatch) is at least the mean + 2.5 standard deviations and 10 events.

   Each detector returns one **finding** (`F1`, `F2`...) with aggregate metrics and up to 5
   examples. The queries read a projection of the visible columns only, never `label_*`.
2. **The model writes hypotheses that must cite findings.** One LLM call (medium effort)
   returns a summary and up to 5 hypotheses, each with its `finding_ids`, explanation,
   suggested action and confidence. Code checks that every cited finding exists and that every
   finding is read by some hypothesis; on a violation the model gets one retry with the
   violations, then the run fails. With no finding, the model is not called.
3. **Data minimization.** The model gets the findings without the examples' ids: numbers, not
   who. The report keeps the ids for the analyst.
4. **A report, not a change.** The output is an `agent_proposal` of kind `pattern_report`. A
   suggested action is an investigation or a rule to backtest; any rule change goes through
   the existing paths (ADR, policy lifecycle with a human `approved_by`).
5. **Billing:** the internal `risk-platform` consumer, for the use case investigated.

## Implementation
- `domain/patterns.py` (pure): `PatternThresholds`, `Finding`, `Hypothesis`,
  `PatternAnswer`, `check_answer`.
- `ports/pattern_source.py` and the DuckDB adapter; the `pattern_scan` tool
  (`agents/tools.py`), with the window and thresholds fixed by the caller.
- `agents/pattern_investigator.py`: graph `scan → hypothesize → check (one retry) →
  propose`; `PatternInvestigatorService`; a template answer for the `fake` backend.
- CLI: `patterns scan --use-case pix` (detectors only: no model, no cost, no database) and
  `patterns investigate --use-case pix --by analyst-01` (needs `AAO_LLM_BACKEND` and Postgres).

## Consequences
+ On `synthetic-lake-v6`, the last 30 days: every device and network shared by 5 or more
  customers is a credit abuse farm (16 each), and every Pix burst is a mule account (29). The
  young accounts that moved R$ 5,000 or more are mostly mules, but some are legitimate (the
  cost of a volume rule on new customers, ADR-0033). The evals (step 12) measure this with
  the labels.
+ The model cannot invent evidence or skip a finding, and never sees a label or an id.
− Fixed detectors find only known patterns. A new detector is a code change, with a test.
− Thresholds were tuned on synthetic data: rerun `patterns scan` on real data before trusting
  them.

## Alternatives
- **The model queries the lake with the generic lake tools** (`lake_rows`, `lake_count_by`).
  Rejected: more calls and cost, and the result depends on what the model decides to look
  at; fixed detectors are cheaper, reproducible and testable.
- **Detectors only, no model.** Possible (that is `patterns scan`), but grouping the findings
  into a story with next steps is what the analyst asked the agent for.
