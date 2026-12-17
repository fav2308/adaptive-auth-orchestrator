# Runbook: provider SLAs (ADR-0030)

How to change a provider contract, check the decision budget, measure providers every month,
and what to do when a contract breaks. Everything here is SYNTHETIC: the contracts in
`src/orchestrator/catalogs/slas` are placeholders shaped like market ones, the providers are
simulators, and prices are synthetic.

Product-owner decisions behind this runbook:
- synthetic reference numbers (A);
- timeouts from the contracted p99, capped by the 300 ms decision budget (B-i);
- report and alert only, no automatic action (C-i);
- service credits estimated in the report, never in the cost ledger (D).

## 1. What runs where
| Piece | What it does | When |
|---|---|---|
| SLA catalog (TOML) | availability, p95/p99, factor success rate, credit tiers per service | reviewed like code |
| Startup budget check | sums the decision's sequential stages at their timeouts; over 300 ms, the process does not start (`SlaBudgetError`) | every start |
| `provider_calls` (lake) | one row per lookup, dispatch or verify, with status and latency | every `lake export` |
| `providers sla-report` | per month, provider and service: breaches and estimated credits | monthly (and on demand) |
| `providers load-check` | decision p95 under SYNTHETIC load, simulators calibrated on the contracts | before each release |

## 2. Change a contract
A contract is never edited once released. Add a new file with a later `valid_from` and a new
`sla_version`, for example `synthetic-sla-2027-03.toml`:
1. Copy the current file and change only what the new contract changes.
2. Run `make test`. The budget check runs at startup, and the tests build the runtime with
   the shipped catalogs.
3. If a p99 grows, the budget may break. The error lists each stage:
   ```
   decision stages take up to 320 ms (enrichment 140 + pix_volume 20 + sim_check 60 + ...),
   over the 300 ms budget
   ```
   The options, each one a visible decision for the product owner:
   - negotiate a better p99;
   - shorten another stage (`AAO_SHADOW_TIMEOUT_MS` while no policy is in shadow, or
     `AAO_PIX_VOLUME_TIMEOUT_MS`);
   - override a timeout below the p99 (`AAO_PROVIDER_TIMEOUT_MS`, ...), accepting more
     timeouts (and more degraded decisions) than the contract implies.
   Raising `AAO_DECISION_TIMEOUT_MS` above 300 ms breaks the PRD and needs an ADR.
4. Pin a version during a transition with `AAO_SLA_VERSION`. Leave it unset afterwards, so
   the contract in force is chosen by date.

## 3. Before a release: load check
```bash
make load-check      # 1000 decisions, 50 at a time, policy-v3 active and policy-v4 in shadow
```
Each simulated service answers with latencies drawn from a profile calibrated on its
contract: p95 and p99 at 90% of the contracted values, never reaching the p99 timeout. The
check passes when the decision p95, measured as the client sees it, is under 300 ms with no
failed decision. Reference run in a development container: p50 79 ms, p95 140 ms,
p99 161 ms.

Slow providers, to see the fail-safe at work:
```bash
python -m orchestrator.cli providers load-check --latency-scale 2.5
```
The p95 stays under budget, because each call stops at its timeout. The cost shows as
degraded decisions (`DEVICE_SIGNAL_UNAVAILABLE`, `BUREAU_SIGNAL_UNAVAILABLE`), with more
friction on login and denials on high-value Pix (rule 7). In one run, 219 of 500 decisions
were degraded.

The check runs in memory: it tests the code path against the contracts, not the hardware.
Load-test the target environment (Postgres, Redis, network) separately.

Local runs with Docker use the calibrated simulators (`AAO_SIM_LATENCY_PROFILE=sla` in
`.env.example`). OTP and face then take about a second, as they would in production. Set it
to `fixed` for the old fixed latencies.

## 4. Every month: SLA report
After the month's `lake export`:
```bash
python -m orchestrator.cli providers sla-report --lake data/lake --month 2026-12 \
  --json sla-2026-12.json --fail-on-breach
```
- Exit code 0: every judged contract was met.
- Exit code 2: at least one breach. The report is still printed. Point the scheduled job's
  alert at this code.
- Exit code 1: the report could not run (no lake, unknown version, ...).

Each line shows calls, availability, timeout rate, p95/p99, the month's spend and the
estimated credit. Lines with fewer than 100 calls (`--min-calls`) are shown but not judged.

## 5. When a contract breaks
Nothing changes by itself (C-i). The report is evidence for people to act on:
1. **Check our side first.** A latency breach without errors can be our network or our
   timeouts. Compare with the provider's dashboard and look at `/inspect` for the slowest
   events (`SELECT * FROM provider_calls WHERE provider = '...' ORDER BY latency_ms DESC`
   with `lake query`).
2. **Open a ticket with the provider**, attaching the JSON report (month, calls,
   availability, percentiles). It holds no personal data: provider, service, status and
   latency only.
3. **Claim the credit.** The report's estimate is the credit tier's rate times the month's
   spend for the service. The provider's statement is what counts. The ledger never changes:
   a credit received is a finance matter, outside the cost events.
4. **If it repeats**, the product owner decides: renegotiate, add a second provider behind
   the same port, or lower the timeout. Each is an ADR. Routing between providers is not
   automatic.

## 6. Demo a breach (local)
With `make up` (Postgres storage), set `AAO_SIM_FAILURE_RATE=0.03` in `.env` and restart the
API: 3% of provider calls fail. Send traffic (the `/inspect` scenarios), then:
```bash
make lake-export
python -m orchestrator.cli providers sla-report --min-calls 1
```
The device, bureau and SIM lines show availability around 97%, breaches, and credit tiers.
