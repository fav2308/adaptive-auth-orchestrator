# ADR-0019: Agent runtime (LangGraph), per-run limits, append-only runs and proposals
**Status:** Accepted · **Date:** 2026-12-16

## Context
Phase 3 adds four agents that work outside the decision path (ADR-0002): the explainer, case
review, the policy optimizer and the pattern investigator. Before any of them exists, they need
one shared base that:
- calls models only through `LlmGateway` (ADR-0018: consumer check, masking by type,
  metering, audit);
- can read data but never change it;
- cannot run away in cost or tokens;
- leaves an append-only record of what it did and what it suggested, holding masked data only
  (CLAUDE.md rules 5 and 9).

Decisions approved with the Phase 3 plan:
- **4.** LLM cost counts toward the monthly budget but never blocks.
- **8.** The ground truth comes from the synthetic labels plus human verdicts. Agents must
  therefore not read the labels, or the evals would measure a leak.
- **9.** Approvals happen through the CLI with `approved_by`.

## Decision
1. **LangGraph, hosted by us**, as ADR-0002 already decided.
   - An agent (`agents/runtime.py`, protocol `Agent`) has a `name`, a `version` and a default
     `AgentBudget`.
   - It builds a compiled `StateGraph` for each run, around an `AgentSession`.
   - Graph nodes act only through the session:
     - `ask` / `ask_json`: LLM calls via the gateway. `ask_json` validates the answer as one
       JSON object of a Pydantic model and tolerates code fences.
     - `tool`: read-only tools.
     - `propose`: adds a proposal.
   - Tool use is driven by the graph: a node decides which tool to call. The model does not
     choose tools in this step. If the pattern investigator needs model-chosen tool calls,
     `LlmRequest` gains tool definitions in that step.
2. **Per-run limits** (`AgentBudget`):
   - Limits: LLM calls, tokens (input + output of every attempt, cache included), cost in
     BRL, tool calls, and LangGraph super-steps (`recursion_limit`).
   - Every limit is checked **before** each call. A run can overshoot the token or cost limit
     only by the one call that crossed it. Each call's `max_tokens` is also capped to the
     tokens left.
   - A reached limit ends the run with status `budget_exceeded`. This limit is separate from
     the monthly budget, which still only alerts (decision 4).
3. **Read-only tools** (`agents/tools.py`):
   - Tools are built only from read ports, so no tool can write.
   - The first tools are `lake_schema`, `lake_rows` and `lake_count_by`, over the
     `LakeReader` port (`adapters/lake_reader_duckdb.py`).
   - Table and column names must belong to the lake's schema. Every value is a bound
     parameter, and results are capped at 100 rows.
   - **`label_*` columns are invisible**: they are not in the schema, and selecting,
     filtering or grouping on them is refused.
   - Tool results can contain anything. Nodes pass them to prompts through
     `masked_json()`, and `MaskedText` refuses anything unmasked.
4. **Recording**:
   - A run is written **once, when it ends**, whatever the outcome (`completed`,
     `budget_exceeded`, `refused` or `failed`). The write includes its proposals and an
     `agent_run` audit entry, all in one transaction (`AgentStore`; adapters for memory and
     Postgres).
   - The run row keeps: context, trigger (`on_demand` / `scheduled`), `requested_by`,
     subject, status, error (type plus masked and truncated message), budget, usage, cost,
     and one step per LLM or tool call. A step records names, sizes, tokens, cost and stop
     reason, **never text**.
   - LLM costs carry `triggered_by_event_id = run_id`, so a run's cost can be traced in
     `cost_event`.
   - Errors inside the graph end the run and are recorded rather than raised. An
     unregistered consumer is rejected before anything runs.
5. **Proposals** (`agent_proposal`):
   - Kind, subject, summary, JSON payload.
   - A proposal with detectable personal data cannot be built, and `requested_by` and
     `subject_ref` are checked the same way.
   - Only a completed run keeps its proposals.
   - A proposal changes nothing. Acting on one is a separate, human-approved fact in later
     steps (case review verdicts, policy drafts).
6. **Database**:
   - Migration 0010 creates `agent_run` and `agent_proposal`, with the `forbid_mutation`
     triggers (append-only).
   - Agent runs are not exported to the lake yet.
7. **Gateway**: `LlmGateway.complete_metered` returns the answer together with the BRL it
   cost (the sum of its cost events). The runtime uses it to enforce the cost limit.

## Consequences
- **Upside**:
  - Agents in steps 8–11 only describe a graph. Limits, masking, cost and audit come from the
    runtime.
  - Evals stay honest because agents never see the labels.
- **Crash during a run**:
  - A process that dies mid-run leaves its LLM calls audited and billed under the run id, but
    no `agent_run` row. Such orphan calls can be found by `event_id`.
  - Writing a start row would need a second, mutable state, which the append-only model rules
    out.
- **Dependencies**: `langgraph` (and its dependency `langchain-core`). Only the graph engine
  is used; no LangChain model wrappers.
- **Retention**: retention of runs and proposals is still deferred to a future ADR (Phase 3
  decision 10).
