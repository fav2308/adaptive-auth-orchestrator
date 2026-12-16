# ADR-0021: Case review with a human in the loop; verdicts as labels
**Status:** Accepted · **Date:** 2026-12-16

## Context
Some decisions end in `manual_review`:
- credit requests with a very high score or degraded signals;
- profile changes with a high score;
- credit challenges that fail safe.

Someone has to look at each of these cases. The Phase 3 plan (step 9) asks for:
- a queue of these cases;
- an agent that suggests an opinion with evidence;
- a human who decides through the CLI (decision 9);
- the verdict recorded append-only with the reviewer's name, and used as a ground-truth label
  (decision 8).

The constraints are:
- the agent never decides;
- no personal data reaches the model;
- agents cannot see labels, so evals stay honest (ADR-0019).

## Decision
1. **Queue.** The queue lists every `decision` audit entry whose outcome is `manual_review`
   and that has no verdict yet, oldest first.
   - It is read from the audit trail itself. Migration 0012 adds a partial index on
     `audit_event` for it.
   - When an event is decided again, only its latest decision counts.
2. **Agent `case-reviewer` v1** (LangGraph): `history` → `assess` → `verify` → `propose`.
   - `history`: if lake tools are configured, read-only aggregates from the lake:
     - the subject's events by use case and by channel;
     - the subject's exported decisions by outcome;
     - how many distinct subjects used the device.
     The ids are used only to query the lake. The model receives **counts only, never ids**.
     Without a lake, the history is `unavailable`.
   - `assess`: one LLM call at **high effort**. The answer is structured JSON:
     - `recommendation`: `fraud`, `legitimate` or `inconclusive`;
     - `confidence`;
     - `rationale`;
     - 1–10 `evidence` items, each tagged with its source (`decision` or `history`).
   - `verify`: the run fails if the opinion cites history that was not available.
   - The opinion is a proposal of kind `review_opinion` about `decision:<audit id>`. It is
     cached per decision and agent version; `--refresh` asks again.
   - **Billing**: opinions are billed to the internal **`risk-platform`** consumer (CC-9100),
     using the event's use case.
     - Reason: the requester is an internal analyst, not a consumer.
     - This reads decision 3 ("internal" goes to risk-platform). If the product owner prefers,
       the cost can be billed to the consumer that owns the event instead.
3. **Verdict** (`review_verdict`, migration 0012):
   - The table is append-only and holds one row per decision (`UNIQUE decision_audit_id`).
   - Each row has:
     - the verdict;
     - the reviewer, a username (an e-mail is refused);
     - optional notes, masked with `mask()` before they are stored;
     - the agent opinion the reviewer saw, if any, and what it recommended (`agreed_with_agent`
       is derived from it).
   - The verdict and a `review_verdict` audit entry are written in one transaction.
   - The verdict is final: the database refuses to update or delete it. Correcting one would
     need a new kind of fact, left out of scope.
4. **CLI** (decision 9: approvals through the CLI with a named person). There is no HTTP
   endpoint for review in this step.
   - `review queue`
   - `review suggest <event_id> --by <user> [--lake DIR] [--refresh]`
   - `review decide <event_id> --verdict ... --by <user> [--notes ...]`
5. **Label.** The lake export adds a `review_verdicts` table. The verdict sits in
   **`label_verdict`**, which `LakeReader` hides from agents like every other `label_*` column.
   - Backtests and evals (step 12) can join it with `decisions`.
   - `agent_recommendation` stays visible: it is the agent's own output.
6. **Fake backend.** `AAO_LLM_BACKEND=fake` answers each agent from its own deterministic
   template (`bootstrap.FAKE_TEMPLATES`). An agent without a template fails cleanly.

## Consequences
- Reviewers get a quick first opinion with evidence. The decision stays theirs, and every
  agreement or disagreement with the agent is recorded, which feeds the step-12 eval.
- Human verdicts become labels without leaking to agents.
- There is no review page yet: `/inspect` shows the queue in step 13, view only.
- A verdict does not change the original decision or reopen a challenge. Acting on it (for
  example, unblocking a credit) belongs to the consumer's systems.
