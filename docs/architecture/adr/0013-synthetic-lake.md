# ADR-0013: Synthetic lake (Parquet + DuckDB) with ground-truth labels
**Status:** Accepted · **Date:** 2026-12-16

## Context
Phase 3 needs history: behavioral features (PRD §5), backtests of policies (ADR-0011), and
data for the out-of-band agents and their evals (FR-12, ADR-0002). The repository is public, so
the data must be **synthetic** (CLAUDE.md rule 10), and the tests must stay deterministic.
ADR-0001 already picked Parquet + DuckDB for the prototype lake.

## Decision
1. **Generator** (`adapters/lake_generator.py`, a simulator in the sense of ADR-0004): one
   `random.Random(seed)`, no wall clock, so the same `LakeConfig` gives the same rows.
   Defaults approved by the product owner: 50,000 subjects, 500,000 events, 90 days, about
   0.5% fraud, seed 42. The window ends on a Brasília calendar date (`--end-date`, default today).
2. **One fact table, `auth_events`**: one row per past event as the orchestrator saw it:
   consumption context (from the SYNTHETIC consumer registry), event, device and bureau signals
   at that moment (`NULL` when the provider was down, about 1% and 0.5%) and three ground-truth
   columns `label_is_fraud`, `label_scenario`, `label_attack_id`.
3. **Scenarios**: legitimate traffic (heavy-tailed activity, day-time hours, some legitimate new
   phones and location mismatches as false-positive noise) and four attacks, as whole
   sequences that lean towards the night:
   - `account_takeover`: new risky device on a good account, logins, maybe a profile change,
     then high-value Pix;
   - `sim_swap`: profile change from a clean-looking new device, then login and Pix (hard case);
   - `mule_account`: fresh account, often KYC pending, burst of mid-value Pix;
   - `credit_abuse`: one emulator or rooted "farm" device opens credit for several new accounts.
4. **No leakage of the label**: subject and device ids are random (`subj-<hex>`, `dev-<hex>`).
   Labels live only in `label_*` columns; agents and anything that imitates production must not
   read them (enforced from step 7 by giving agents views without them).
5. **Storage**: `<lake>/auth_events/dt=YYYY-MM-DD/part-0.parquet` (hive partitions, `dt` = UTC
   date of `occurred_at`) plus `_manifest.json` (synthetic flag, generator version, config,
   counts, no timestamps). Money is `DECIMAL(12,4)` in Parquet and DuckDB, built from integer
   cents. `data/` and `*.parquet` are git-ignored; the lake is generated, never committed.
6. **Safety of overwrite**: `lake generate --overwrite` replaces a lake only if the directory has
   a manifest, so a wrong path never deletes a directory the tool did not create.
7. **Replayable**: `row_to_event` rebuilds the domain `AuthEvent` and `Signals` of any row; the
   tests validate every generated row through it. The backtest (step 5) uses the same function.

## Consequences
+ Backtests and evals get labels that real data rarely has, at no privacy risk.
+ The default lake takes about 17 s to generate and about 40 MB on disk.
− Synthetic behavior can hide real-world patterns (PRD risk): weights tuned on this lake are
  only a starting point. The generator is versioned so results name the data they came from:
  `synthetic-lake-v2` caps activity weights and makes legitimate phone changes rarer (v1 had a
  "legitimate" subject with 15,000 events and 286 devices, found by the feature store, ADR-0015).
− Signals are snapshots per event, not dimension tables; enough for scoring and features.

## Alternatives
- Commit a sample lake: rejected, binary files in git and a stale sample; the seed is enough.
- Faker-style libraries: not needed for opaque ids and would add a dependency.
- Generate through the running API: realistic but slow, and it would bill simulated costs.
