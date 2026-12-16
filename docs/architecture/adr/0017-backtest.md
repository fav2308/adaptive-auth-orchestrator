# ADR-0017: Backtest engine over the labeled lake
**Status:** Accepted · **Date:** 2026-12-16

## Context
Scorer v2 runs in shadow (ADR-0016). Before anyone proposes activating a scorer or a policy, the
team (and, later, the policy optimizer agent of step 10) needs a repeatable comparison on
labeled history: fraud caught, friction on legitimate users and cost, per use case and attack
scenario. The SYNTHETIC lake (ADR-0013) has ground-truth labels.

## Decision
1. **Same decision code as the API.** A candidate is a scorer (`rules-v1`, `rules-v2`) plus a
   registered policy file. Each event is scored, evaluated with the consumer's override and
   finalized (factor selection, fail-safe) by `domain/finalize.py`, now shared with
   `DecisionService`. The backtest never reimplements a rule.
2. **Point in time, like production.** Features are recomputed with the online definition
   (`compute_snapshot`, ADR-0015) at the start of each refresh window (default 24 h, as a daily
   `make features`), only for the ids of that window's events. A candidate never sees an event
   at or after its features' `as_of`. `--refresh-hours` shows what fresher features would buy.
3. **Labels only count.** `ports/backtest.py` (`LabeledEvent`, `BacktestSource`) carries the
   labels to the evaluation; features and scorers never read them. Only `auth_events` has labels;
   exported decisions (ADR-0014) are not replayed.
4. **Metrics** per candidate, overall, per use case and per scenario: outcomes for fraud and
   legit events, fraud and attack interception ("not simply allowed"), fraud value allowed,
   legit friction rate, mean friction (factor friction 0-5, 5 for a deny or review), factors
   asked of fraudsters and of legitimate users, and estimated cost (enrichment for each provider
   call with a result, plus the factor's expected cost) at **one price instant** for all
   candidates. Money is `Decimal`.
5. **Outputs**: a Markdown comparison (first candidate = baseline, deltas in pp) and the full
   report as JSON (`--json`), which loads back (`BacktestReport`). CLI
   `python -m orchestrator.cli backtest` and `make backtest`. The first report is committed in
   `docs/backtests/`.

## Consequences
+ Any scorer or policy change can be compared on the same events in seconds (14 days of the
  default lake, 72k events, three candidates: about 25 s).
+ The step 10 optimizer gets a measurable objective; evals (step 12) can reuse it.
− **Attacker success after a step-up is not modelled**: a SIM swap that receives the SMS OTP,
  or an account takeover with a stolen transactional password, counts as intercepted. Which
  factor each attack defeats is a product decision, still open.
− Results are on SYNTHETIC data with placeholder weights: they compare candidates, they do not
  estimate real fraud rates.
− Replays are in-process and single-threaded; a much larger lake would need sampling or
  partitioned runs.

## Alternatives
- Exact per-event features with DuckDB window functions: fresher than production would ever be
  and a second definition of every feature (training/serving skew). Rejected; refresh windows
  approximate the real batch.
- Replaying through the HTTP API: realistic but slow and would write cost and audit events.
