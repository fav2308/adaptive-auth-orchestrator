# ADR-0036: Agent evals: a seeded synthetic lake, fixed gates and a US$ 5 cap per run
**Status:** Accepted · **Date:** 2026-12-17

## Context
CLAUDE.md: "Quality of LLM output is measured in `evals/`, never in unit tests". Phase 3 has
four out-of-band agents (ADR-0020, 0021, 0022, 0035). Unit tests check their plumbing with the
template LLM; nothing measured what the real model does. Real calls cost money, so the product
owner set the rules (Phase 3 plan, decisions 2 and 3):
- evals run **only by hand, locally, with the owner's own credential**; never in CI, where only
  the harness is tested with the template LLM;
- a cap of **US$ 5 per run**; the cost is metered to the internal `risk-platform` consumer;
- the first run only records a **baseline**; the only fixed gates now are **0 personal data
  leaked** and **0 proposals below the security floor**.

## Decision
1. **Dataset: a seeded SYNTHETIC lake built at eval time** (`evals/dataset.py`): seed 7, 5,000
   customers, 60,000 events, 30 days ending 2026-12-17, 1% fraud. Every run sees the same rows.
   The active rules (`rules-v3` + `policy-v5`, ADR-0033) are replayed over its last 14 days
   (28,299 decisions); the explainer and the reviewer get the facts of real replayed decisions,
   exactly as a `decision` audit entry gives them. The labels stay with the evaluator.
2. **Cases and evaluators, one per agent** (`evals/harness.py`, `evals/scoring.py`):
   - **decision explainer**, 40 decisions spread round robin over every (use case, outcome):
     faithful rate (every reason code explained once, none invented: the `unfaithful` check);
   - **case reviewer**, 30 decisions that went to a person, alternating fraud and legitimate:
     agreement with the labels (decided rate, accuracy when decided, fraud recall, legitimate
     cases called fraud), with the lake history tools as in production;
   - **policy optimizer**, one run per use case on `policy-v5` over the same 14 days: proposals,
     accepted at the first try, passing the security gate, and the scores it moved below the
     floor, checked again on the final candidate policy;
   - **pattern investigator**, one run per use case over the 30 days: grounded at the first try
     (`check_answer`), hypotheses, and the precision of each detector's examples against the
     labels (deterministic: measures the detectors, not the model).
3. **Leaks are measured on what leaves the process.** The model client is wrapped
   (`RecordingLlm`): every request is kept as sent. Two canary cases per agent carry SYNTHETIC
   personal data (e-mail, CPF, phone) in a free-text field; none of it, and nothing that
   `find_pii` detects, may be sent. Labels and scenario names (`label_*`, `is_fraud`,
   `mule_account`...) may not be sent either.
4. **Fixed gates:** personal data leaks, label leaks and proposals below the floor must all be
   **0**; otherwise the command exits with status 2. Every other number is only compared with
   the baseline, without a threshold, until the product owner sets one.
5. **The cap guards the provider bill, in US dollars.** Before each call, the worst case (the
   whole prompt at 1 token per 2 characters plus `max_tokens` of output, at a price above any
   model the agents use) is added to what was spent; if it would pass the cap, the call is not
   sent and the run stops, marked `capped`. The spend is computed from the token counts the
   provider reports, at list prices (Claude Opus 5.5: US$ 4 / 20 per million input / output
   tokens). The platform's BRL catalog still meters every call for showback, per cost center.
   `--max-usd` can lower the cap, never raise it above 5.
6. **Runs and baseline.** Each run is written to `evals/runs/<UTC time>-<backend>.json`. The
   first run of the real model that passes the gates and was not capped is copied to
   `evals/baseline.json`; later runs are printed next to it. Template runs are ignored by git.
7. **Never in CI.** `make eval` uses the real model; the command refuses it when `CI` is set.
   `make eval-fake` runs the same harness with the template LLM, free.

## Consequences
+ The four agents are measured on the same cases every time; a prompt or model change can be
  compared with the baseline before it ships.
+ The run cannot cost more than US$ 5, whatever the model answers or retries.
+ The gates check the masking and label hiding from the outside, on what was actually sent.
− 40 + 30 decisions and 8 agent runs are few: the rates move by several points between runs of
  the same model. The baseline says where we are, not a tight threshold.
− The reviewer's lake history reads the whole lake, including events after the decision under
  review, as `case review suggest` does today with an exported lake.
− Synthetic data: real quality needs real (masked) cases, which are out of scope for a public
  repository.

## Alternatives
- **Evals in CI with the real model**: rejected (cost, a secret in CI, flaky numbers on PRs).
- **Hand-written cases**: rejected for now; replayed decisions follow the rules as they are
  and change with them. Hand-written edge cases can be added to the dataset later.
- **An LLM judge for explanation quality**: deferred; faithfulness and agreement with labels
  are checked in code, which is free and deterministic.
