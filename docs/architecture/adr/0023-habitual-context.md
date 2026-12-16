# ADR-0023: Habitual context lowers login risk (scorer v3, features-v2)
**Status:** Accepted · **Date:** 2026-12-16

## Context
A legitimate customer who logs in from their own phone, on their usual Wi-Fi and near home
should only need the login credential (password or Face ID). The product owner set the goal: **at
most 3% of legitimate logins with friction**.

Definitions agreed with the product owner (rule fine-tuning, block 1):
- **A.** The login credential (password or device Face ID) always happens in the app and is
  not friction. The orchestrator only decides the **extra** challenge.
- **B.** Device Face ID does not count as a factor yet: that needs behavioral sensors we do not
  have. The transactional password stays the LOW factor.
- **C.** The context is habitual when all three hold:
  - the device has been bound to the customer for more than 30 days;
  - the network was already seen with the customer in the last 90 days;
  - the location is within 50 km of a habitual place.
- **D.** Option (i): a habitual context **reduces** points. It never guarantees `allow`, and
  strong signals override it.
- **E.** Goal: 3% of legitimate logins with friction.

The score had no way to see any of this: it only adds risk, and the event had no network or
location.

## Decision
1. **Event.** `AuthEvent` and `POST /v1/decisions` accept two optional fields:
   - `network_id`: a pseudonymous fingerprint of the Wi-Fi or carrier network, computed by the
     consumer. It is never an IP address.
   - `location`: `{lat, lon}`, rounded to 0.1° (about 11 km) when received. That is enough to
     compare against habitual places and too coarse to locate a person (LGPD minimization).
   Neither field is ever sent to an LLM: the explainer's and case reviewer's facts leave them
   out.
2. **Features `features-v2`.** Each subject gains three capped lists (20 entries each):
   - `devices_first_seen`: devices used in the 90-day lookback with their first use;
   - `networks_90d`: networks seen;
   - `places_90d`: coarse cells with at least 2 events.
   The version bump changes the Redis keys. Lakes written before this have no context columns:
   their lists stay empty.
3. **Scorer `rules-v3`** = `rules-v2` plus one trust rule, `HABITUAL_CONTEXT`.
   - It **subtracts 20 points** when all three conditions in C hold.
   - It applies to **login only**.
   - It is off when the event or the features miss any piece: unknown is never habitual.
   - It is off when a strong signal fired: `DEVICE_EMULATOR`, `DEVICE_ROOTED` or
     `KYC_REJECTED`. A bureau fraud flag does **not** switch it off: the flag keeps its own
     points (product decision).
   - The score never goes below 0. The code is in the explainer glossary.
4. **Shadow.** `rules-v3` replaces `rules-v2` as the shadow scorer. Phase 3 decision 6 still
   holds: shadow only, never the decision. `rules-v2` stays in the backtest for comparison, and
   the backtest's default candidates are v1, v2 and v3.
5. **Synthetic lake `synthetic-lake-v3`.**
   - Customers have 1 to 3 networks and 1 or 2 places in one metro area. 8% of their events
     come from a new network, 4% from a trip (another city, mostly with a location mismatch),
     and 2% carry no context.
   - Takeover attackers use their own network, from another city (from the victim's city in
     half of the SIM swaps).
   - Mules use their own context, but have no history.
   - Device farms use a new network.

## Consequences
- In the 14-day backtest (`docs/backtests/2026-12-16-rules-v3.md`), 79% of legitimate logins
  are in a habitual context. Login friction is 3.46%, against 4.83% with v2. Interception is
  unchanged.
- Security-floor denials (`KYC_REJECTED`) **count** toward the 3% goal (product decision).
- With `policy-v1` the 3% goal is not met. What remains:
  - about 0.8 pp are floor denials;
  - about 1.35 pp are provider outages (fail-safe `on_degraded`), most of them in a habitual
    context; outage rates are SYNTHETIC assumptions (1% device, 0.5% bureau);
  - about 0.8 pp are subjects with 2 fraud flags or flags outside a habitual context;
  - then trips and pending KYC.
  The product owner approved not treating a bureau-only outage as degraded on login
  (ADR-0024, `policy-v3`). With `rules-v3` and `policy-v3`, login friction is 2.96% with the
  same interception, which meets the goal.
- Production benefits only once `rules-v3` is promoted from shadow, and once consumers send
  `network_id` and `location`.
- Not modeled yet: a stolen, unlocked phone used on the victim's own Wi-Fi. That scenario is
  what the "never guarantee `allow`" choice (D) protects against, and the behavioral sensors
  in B would address it.
