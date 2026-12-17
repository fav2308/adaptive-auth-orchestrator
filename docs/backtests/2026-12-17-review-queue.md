# Review queue sizing 2026-12-17: held Pix deadlines (SYNTHETIC data)

How it was produced (ADR-0034, step 3), on `synthetic-lake-v6`:
```bash
python -m orchestrator.cli lake generate --end-date 2026-12-17 --overwrite  # synthetic-lake-v6
python -m orchestrator.cli review-load --days 90 --face-bureau-since 2026-09-17
python -m orchestrator.cli review-load --days 90 --face-bureau-since 2026-09-17 --handle-minutes 20
```
The candidate is `rules-v3+policy-v5` (default), and the deadline is 30 min by day and 60 min at night.

## Reading guide and findings
- Over 90 days, 762 Pix were held for review, about 8.5 a day (49 of them legitimate). There
  were also 485 other reviews with no deadline (credit, profile change, failed bureau
  selfies), about 5.4 a day. At 10 minutes a case that is about 2.3 hours of work a day. The
  cost of the deadline is **coverage**, not volume: someone must be on duty at every hour,
  night included (held Pix are spread over the 24 hours, a little more at night).
- Arrivals come in **bursts**. Each hour's mean is under 0.6 held Pix, but the busiest day
  reaches 9 in one hour (00h) or 8 (03h, 07h): a mule account sends several Pix within
  minutes. Erlang C assumes steady arrivals, so at the busiest days it asks for 2 or 3
  analysts every hour (50 analyst-hours a day). The replay of the real arrivals is the better
  guide.
- **Replay, 10 min per case:** 1 analyst on duty around the clock decides 99.6% of held Pix on
  time. The 3 that expire are all fraud (denied anyway). 2 analysts decide all of them.
- **Replay, 20 min per case:** 1 analyst decides only 79.7% (155 expire, 1 legitimate). 2
  analysts reach 97.6% (18 expire, none legitimate), and 3 reach 99.9%.

| Analysts on duty | On time, 10 min/case | Expired (legit) | On time, 20 min/case | Expired (legit) |
|---:|---:|---:|---:|---:|
| 1 | 99.6% | 3 (0) | 79.7% | 155 (1) |
| 2 | 100.0% | 0 (0) | 97.6% | 18 (0) |
| 3 | - | - | 99.9% | 1 (0) |

### For the product owner
- The staffing depends on the **handling time**: 1 analyst on duty is enough at 10 minutes a
  case, 2 are needed at 20. That time is an assumption: confirm it with operations (the
  case-review agent's opinion is meant to shorten it).
- The other reviews fit in the idle time of the same analyst. Live deadlines come first in the
  queue (decision C), but an analyst who has just started a credit case finishes it first,
  which can delay a Pix by up to one handling time. The replay does not model this delay.
- These are synthetic volumes (about 5,500 events a day). Rerun `review-load` on the real lake
  before staffing: the hourly shape and the size of the bursts are what matter.

## Full report, 10 min per case

- Window: 2026-09-20 .. 2026-12-19 (90 days), hours in Brasília time.
- Deadline: 30 min by day (06:00-20:00), 60 min at night (ADR-0034).
- Assumed handling time 10 min per case; target 95% of held Pix decided by the deadline (Erlang C).
- Held Pix: 762 (49 legitimate); other reviews, no deadline: 485.
- Erlang C, analyst-hours per day: 24 at each hour's mean, 50 to cover each hour's busiest day.
- Replay of the real arrivals: 1 analyst(s) on duty around the clock meet 95% (99.6% on time).

### Replay: analysts on duty around the clock

| Analysts | Held Pix on time | Expired | Legitimate customers expired |
|---:|---:|---:|---:|
| 1 | 99.6% | 3 | 0 |
| 2 | 100.0% | 0 | 0 |

### By hour

| Hour | Deadline | Held Pix/day | Busiest day | Erlang (mean) | Erlang (busiest) | Expired (1) | Expired (2) | Other reviews/day |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 00h | 60 min | 0.43 | 9 | 1 | 3 | 0 | 0 | 0.14 |
| 01h | 60 min | 0.51 | 7 | 1 | 2 | 0 | 0 | 0.11 |
| 02h | 60 min | 0.40 | 4 | 1 | 2 | 0 | 0 | 0.18 |
| 03h | 60 min | 0.51 | 8 | 1 | 2 | 0 | 0 | 0.20 |
| 04h | 60 min | 0.52 | 6 | 1 | 2 | 0 | 0 | 0.20 |
| 05h | 60 min | 0.38 | 7 | 1 | 2 | 0 | 0 | 0.10 |
| 06h | 30 min | 0.38 | 5 | 1 | 2 | 1 | 0 | 0.19 |
| 07h | 30 min | 0.41 | 8 | 1 | 3 | 1 | 0 | 0.23 |
| 08h | 30 min | 0.33 | 5 | 1 | 2 | 0 | 0 | 0.12 |
| 09h | 30 min | 0.41 | 6 | 1 | 2 | 0 | 0 | 0.28 |
| 10h | 30 min | 0.37 | 6 | 1 | 2 | 0 | 0 | 0.34 |
| 11h | 30 min | 0.29 | 4 | 1 | 2 | 0 | 0 | 0.32 |
| 12h | 30 min | 0.22 | 4 | 1 | 2 | 0 | 0 | 0.26 |
| 13h | 30 min | 0.24 | 6 | 1 | 2 | 0 | 0 | 0.22 |
| 14h | 30 min | 0.31 | 5 | 1 | 2 | 0 | 0 | 0.30 |
| 15h | 30 min | 0.19 | 4 | 1 | 2 | 0 | 0 | 0.32 |
| 16h | 30 min | 0.18 | 3 | 1 | 2 | 1 | 0 | 0.29 |
| 17h | 30 min | 0.13 | 6 | 1 | 2 | 0 | 0 | 0.18 |
| 18h | 30 min | 0.23 | 5 | 1 | 2 | 0 | 0 | 0.28 |
| 19h | 30 min | 0.26 | 4 | 1 | 2 | 0 | 0 | 0.41 |
| 20h | 60 min | 0.41 | 5 | 1 | 2 | 0 | 0 | 0.22 |
| 21h | 60 min | 0.36 | 4 | 1 | 2 | 0 | 0 | 0.16 |
| 22h | 60 min | 0.42 | 5 | 1 | 2 | 0 | 0 | 0.14 |
| 23h | 60 min | 0.57 | 6 | 1 | 2 | 0 | 0 | 0.19 |

Analysts are those needed for held Pix alone; the other reviews have no deadline and fill the remaining time. Expired (n): held Pix of that hour that expire in the replay with n analysts on duty.

