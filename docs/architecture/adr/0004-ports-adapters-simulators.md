# ADR-0004: Ports & adapters with simulators and synthetic data
**Status:** Accepted · **Date:** 2026-12-15

## Context
The repository is public: no real credentials, contracts or personal data. We still want a
realistic architecture and demonstrable numbers.

## Decision
All external systems (device fingerprint, bureaus, biometrics, OTP channels, LLM) sit behind
interfaces in `ports/`. The repo ships **simulators** with configurable latency, failure rate and
unit cost, plus a **synthetic behavioral data generator** writing Parquet queried with DuckDB.
Real adapters are plugged via configuration and documented, not committed.

## Consequences
+ Safe to publish, deterministic tests, reproducible cost × friction × fraud simulations.
− Results depend on synthetic assumptions; stated as a limitation in the README/PRD.
