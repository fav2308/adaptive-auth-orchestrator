# ADR-0011: Policy lifecycle (draft → shadow → active) and shadow evaluation
**Status:** Accepted · **Date:** 2026-12-16

## Context
FR-4 asks for versioned policies. Changing thresholds blindly is risky: the product owner wants to
see what a new policy *would* decide before it decides anything, and to roll back without a
deploy (Phase 2 plan, step 8; decision D for how changes are approved).

## Decision
1. **A policy version is an immutable file** (`catalogs/policies/<version>.toml`), registered once
   under its label (`policy_version`, with the JSONB document and its SHA-256). Registering the
   same label with other content is an error.
2. **Status comes from append-only transitions** (`policy_transition`), each with `approved_by`:

   | To | From | Side effect |
   |---|---|---|
   | `shadow` | `draft` | the previous shadow goes back to `draft` |
   | `active` | `draft`, `shadow`, `retired` (rollback) | the current active becomes `retired` |
   | `draft` | `shadow` | stops shadowing |

   There is no direct transition to `retired`, so exactly one version is always active. Changes
   run under an advisory lock, so two concurrent activations cannot leave two active versions.
3. **The active policy decides.** The **shadow** policy, if any, is evaluated on the same score,
   signals and consumer override. Its result goes **only to the audit entry**
   (`shadow: {policy_version, outcome, required_assurance, reason_codes, diverges}`), never to
   the response, the cost ledger or a challenge. An exception in it is recorded as
   `{"error": ...}` and never fails the decision.
4. **Security floors (FR-11) and consumer overrides also apply to the shadow policy**, so the
   comparison is like for like.
5. Policies are served from a refreshed snapshot (ADR-0009); startup refuses to run with no active
   policy. `policy-v1.toml` is tested to equal the `POLICY_V1` constant in code; `policy-v2.toml` is
   a SYNTHETIC candidate used to demonstrate shadow mode, not a calibration proposal.

## Consequences
+ A candidate policy can run on real traffic with zero effect, and its divergences can be counted
  from the audit trail (and seen on `/inspect`, ADR-0007) before activation.
+ Rollback is one CLI command and takes effect within the refresh interval.
− Shadow evaluation adds a second pure evaluation per decision (microseconds).
− Factor selection is not simulated for the shadow result: it compares outcome and assurance only.
  Superseded by ADR-0029: the shadow now runs the full decision path, without side effects.

## Alternatives
- Feature flags per threshold: no single versioned artifact to review, audit or roll back.
- Replaying past traffic offline (backtest): complementary, planned with the policy-optimizer agent
  in Phase 3; it does not replace observing live traffic.
