# ADR-0037: LLM tracing to a self-hosted Langfuse: optional, masked text only, 30 days
**Status:** Accepted · **Date:** 2026-12-17

## Context
The audit trail keeps every LLM call without its text (ADR-0018): hashes, sizes, tokens and
cost. That is enough for showback and accountability, not for debugging a prompt: why did the
reviewer call this case fraud, what did the optimizer get on its retry. Phase 3 planned
tracing; the product owner chose (Phase 3 plan, decisions 4 and 5):
- **self-hosted Langfuse** in an optional docker compose profile, **off by default**,
  receiving **masked text only**;
- **30 days** of retention in Langfuse; agent records in Postgres stay append-only, and their
  retention goes to a future ADR.

## Decision
1. **A tracer port behind the LLM gateway** (`ports/llm_tracer.py`). The gateway, the only way
   to call a model, sends one `LlmTrace` per call after auditing and metering it: the request as
   it left (`MaskedText` only), the answer **masked again** (a model can write something that
   looks like personal data), model, effort, tokens per attempt, BRL cost and the error type.
   No subject, device or event id beyond the trace id.
2. **One agent run is one trace; each call is a generation.** The trace id is the agent run id
   (the gateway's `about_event_id`), or the call id for a call outside an agent. The trace
   carries the consumption context (consumer, cost center, business unit, use case) as
   metadata and tags.
3. **Best effort, never in the way.** The tracer runs under its own timeout (2 s,
   `AAO_LANGFUSE_TIMEOUT_S`); any failure is logged and the call goes on. Tracing exists only
   on the out-of-band LLM path; the decision path never calls the gateway (ADR-0002).
4. **Off by default.** On only when `AAO_LANGFUSE_HOST`, `AAO_LANGFUSE_PUBLIC_KEY` and
   `AAO_LANGFUSE_SECRET_KEY` are all set; one without the others refuses to start. The adapter
   talks to Langfuse's public HTTP API (`POST /api/public/ingestion`), with `httpx`, without
   the Langfuse SDK.
5. **Self-hosted in a compose profile.** `docker compose --profile tracing up -d` adds
   Langfuse (web, worker, and its own Postgres, ClickHouse, Redis and MinIO). Only the UI is
   published (port 3000). A headless setup creates one project with fixed local keys; every
   secret there is a public, SYNTHETIC local default.
6. **30 days of retention, by us.** Automatic retention is an enterprise feature of
   self-hosted Langfuse, so `tracing purge` (default `AAO_TRACE_RETENTION_DAYS=30`) lists the
   traces older than that and deletes them through the public API. Run it daily while tracing
   is on (`make trace-purge`, cron).

## Consequences
+ A prompt, an answer and a retry can be read in Langfuse, per agent run, with cost and
  tokens, without any unmasked personal data leaving the process.
+ No new SDK; one small adapter, tested against a mock transport.
− Masking is pattern based (ADR-0018): a personal value with no detectable shape would be
  traced as it would be sent to the model. Synthetic data only, as everywhere in this repo.
− Retention depends on running `tracing purge`; if it stops, traces stay. Langfuse's own
  retention (enterprise) can replace it.
− The compose profile follows Langfuse's own compose for a given image tag
  (`LANGFUSE_IMAGE_TAG`, default 4); a new major version may need new settings.
− Agent records in Postgres are not covered by the 30 days (append-only, future ADR).

## Alternatives
- **Langfuse SDK / OpenTelemetry**: deferred; one HTTP call per LLM call does not need it.
- **Langfuse Cloud**: rejected for now; self-hosted keeps even masked prompts on our machines.
- **Prompt text in the audit trail**: rejected; the audit trail is append-only and permanent,
  while debugging traces should expire.
