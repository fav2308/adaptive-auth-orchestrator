# ADR-0018: LLM port, personal-data masking and LLM cost metering
**Status:** Accepted · **Date:** 2026-12-16

## Context
Phase 3 adds out-of-band agents (ADR-0002): decision explainer, case review, policy optimizer,
pattern investigator. Before any of them, every LLM call needs one guarded path. The rules are:
- no personal data reaches a model (CLAUDE.md rule 9, LGPD);
- every request has a registered consumer (rule 3);
- cost is a first-class, append-only event (rule 4);
- tests never call a real model.

Product decisions approved with the Phase 3 plan:
1. Model `claude-opus-5-5`.
2. Real calls only locally; CI uses a fake.
3. LLM cost goes to the requesting consumer, and scheduled runs go to an internal cost center.
4. LLM cost counts toward the budget but never blocks.

## Decision
1. **Port** `ports/llm.py` (`LlmClient.complete`) with two adapters:
   - `AnthropicLlm`: the official `anthropic` SDK, local only. Credentials come from
     `ant auth login` or `ANTHROPIC_API_KEY`; none are stored in the repository.
   - `FakeLlm`: scripted and deterministic, for tests, CI and offline evals.
2. **Request settings** in `AnthropicLlm`:
   - Every request uses adaptive thinking and an explicit `effort` (default `medium`), on the
     beta Messages endpoint.
   - It also sends the **server-side refusal fallback** (`fallbacks="default"`, beta
     `server-side-fallback-2026-07-01`). When the model declines, the API re-runs the request on
     the recommended model within the same call. Callers still check `stop_reason == "refusal"`.
   - Thinking blocks are dropped and only text is returned.
3. **Masking by type.** `LlmRequest` accepts only `MaskedText` (`domain/pii.py`), built by
   `mask()`.
   - `mask()` replaces each detected value with a typed placeholder: `[CPF_1]`, `[CNPJ_1]`,
     `[EMAIL_1]`, `[CARD_1]` (Luhn), `[PHONE_1]`, `[CEP_1]`, and `[NUMBER_1]` for 11 or more
     digits.
   - `MaskedText` re-runs detection on construction, so it refuses raw text.
   - Pseudonymous ids, UUIDs, hashes, amounts and timestamps are kept.
   - Names and free-text addresses cannot be detected. Agents must pass structured,
     pseudonymous data, never free text written by a customer.
4. **`LlmGateway`** is the only way to call a model. It:
   - validates the consumption context (`ConsumerRejectedError` before any call);
   - refuses a model that has no price (`UnknownPriceError` before any call);
   - applies a timeout;
   - writes cost events and an `llm_call` audit entry in one journal write, with the
     budgets checked.
5. **What the audit keeps of a prompt**:
   - Kept: purpose, the requested and serving models, effort, a SHA-256 hash of the prompt, its
     size, masking counts, stop reason, refusal category, whether a fallback ran, per-attempt
     usage, the charges and the latency.
   - Never kept: the prompt text or the answer text. Agent records (step 7) store only masked
     data.
6. **Metering.**
   - Cost category `llm`. Catalog items are `llm_input_mtok`, `llm_output_mtok`,
     `llm_cache_read_mtok` and `llm_cache_write_mtok`, priced in BRL per million tokens, with
     the model id as the provider.
   - The prices are their own version (`synthetic-llm-2026-12`): USD list prices × a SYNTHETIC
     exchange rate of 5.50.
   - One cost event per token kind and attempt. Its `unit_cost_brl` is the priced amount for
     that call, rounded half up to R$ 0.0001. The token count and the price per MTok are in the
     audit entry (`charges`).
   - Each attempt is priced at **its own model's** price, using `usage.iterations` when the
     fallback ran. An attempt whose model has no price is priced as the requested model and
     flagged (`priced_as`, warning log).
7. **Who pays.**
   - An answered call is billed, refusals included; a failed or timed-out call is audited and
     not billed (as for providers, FR-8).
   - The cost goes to the caller's consumer.
   - Scheduled agent runs use the internal consumer `risk-platform` (cost center CC-9100,
     business unit `risk`), which never calls `/v1/decisions`.
   - Each call carries the use case (journey) it concerns, because the consumption context
     requires one.
   - LLM cost counts toward the monthly budget and its alerts; it never blocks.

## Consequences
+ Agents (steps 7–11) get masking, metering and audit by construction.
+ Showback and budgets include LLM spend with no new tables. The category is a new value in the
  existing column.
− The regex masking misses names and addresses in free text. Agent inputs must be structured
  data.
− Server-side fallback credits (`usage.fallback_credit`) are not deducted, so the cost may
  overstate a fallback call slightly.
− An LLM call must name one journey. A cross-journey analysis is billed to the journey it is
  mainly about, or split into one call per journey.

## Alternatives
- Provider-side redaction or an NER model for names: more coverage, but it is another service,
  and the agents' inputs are structured anyway. This can be revisited with the evals.
- A cost event with `quantity` in tokens and a per-token price: the BRL type has 4 decimals, so
  per-token prices would round to zero.
- Charging in 1k-token blocks: overcharges small calls by up to 3×.
