# ADR-0002: No LLM in the critical decision path
**Status:** Accepted · **Date:** 2026-12-15

## Context
Authentication decisions must be fast (p95 ≤ 300 ms), reproducible, explainable to regulators
and cheap per call.

## Decision
The decision path is **deterministic**: scorer + versioned policy engine + factor selector.
LLM agents run **out-of-band** (explanations, case review, policy optimization, pattern
investigation) and any change they propose requires human approval.

## Consequences
+ Predictable latency and cost, reproducible decisions, audit-friendly.
+ Clear place where AI adds value without adding risk.
− Natural-language explanations are produced after the fact, from stored reason codes.

## Alternatives
LLM scoring inline (rejected: latency, nondeterminism, cost, regulatory exposure).
