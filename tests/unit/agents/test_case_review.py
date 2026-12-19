"""Case review: queue, agent opinion (suggestion only), human verdict as a label."""

import json
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest

from orchestrator.adapters.lake_generator import LakeConfig, generate
from orchestrator.adapters.lake_reader_duckdb import DuckDbLakeReader
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.agents.case_review import (
    CaseNotFoundError,
    OpinionUnavailableError,
    template_opinion,
)
from orchestrator.agents.tools import lake_tools
from orchestrator.domain.agents import RunStatus
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from orchestrator.domain.enums import CostCategory
from orchestrator.domain.llm import LlmRequest
from orchestrator.domain.review import Verdict
from orchestrator.infra.lake import write_lake
from tests.review_helpers import ReviewEnv


async def test_queue_lists_manual_review_decisions_without_verdict() -> None:
    env = ReviewEnv(None)
    case_id, outcome = await env.decide()
    assert outcome == "manual_review"
    _, other = await env.decide(subject_id="subj-synthetic-0001", device_id="dev-x")
    assert other != "manual_review"
    cases = await env.service.queue()
    assert [c.event_id for c in cases] == [case_id]
    case = cases[0]
    assert case.use_case == "credit_request"
    assert case.opinion is None
    assert "DEVICE_EMULATOR" in case.reason_codes


async def test_opinion_is_a_suggestion_billed_to_risk_platform_and_cached() -> None:
    llm = FakeLlm(template_opinion)
    env = ReviewEnv(llm)
    event_id, _ = await env.decide()
    suggested = await env.service.suggest(event_id, requested_by="analyst-01")
    assert suggested.opinion.recommendation is Verdict.FRAUD
    assert not suggested.cached
    (request,) = llm.requests
    assert request.effort == "high"
    sent = json.loads(request.messages[0].content.text)
    assert sent["history"] == "unavailable"
    assert "subj-demo-fraud-flag" not in request.messages[0].content.text
    costs = await env.costs.for_event(suggested.run_id)
    assert {c.context.cost_center for c in costs} == {"CC-9100"}
    assert {c.category for c in costs} == {CostCategory.LLM}
    # The case stays in the queue, now with the opinion.
    (case,) = await env.service.queue()
    assert case.opinion == suggested.opinion
    again = await env.service.suggest(event_id, requested_by="analyst-01")
    assert again.cached
    assert len(llm.requests) == 1
    fresh = await env.service.suggest(event_id, requested_by="analyst-01", refresh=True)
    assert not fresh.cached
    assert fresh.proposal_id != suggested.proposal_id


async def test_verdict_is_final_linked_to_the_opinion_and_masked() -> None:
    env = ReviewEnv(FakeLlm(template_opinion))
    event_id, _ = await env.decide()
    suggested = await env.service.suggest(event_id, requested_by="analyst-01")
    verdict = await env.service.decide(
        event_id,
        Verdict.LEGITIMATE,
        reviewer="analyst-02",
        notes="cliente ligou, CPF 123.456.789-09",
    )
    assert verdict.opinion_proposal_id == suggested.proposal_id
    assert verdict.agent_recommendation is Verdict.FRAUD
    assert verdict.agreed_with_agent is False
    assert verdict.notes == "cliente ligou, CPF [CPF_1]"
    assert await env.service.queue() == []
    assert await env.reviews.verdict_for(verdict.decision_audit_id) == verdict
    entries = await env.audit.for_event(event_id)
    assert entries[-1].type == "review_verdict"
    assert entries[-1].payload["agreed_with_agent"] is False
    assert verify_chain(await env.audit.read())
    with pytest.raises(CaseNotFoundError, match="already reviewed"):
        await env.service.decide(event_id, Verdict.FRAUD, reviewer="analyst-03")
    with pytest.raises(DuplicateEntryError):
        await env.reviews.record(verdict)


async def test_verdict_without_opinion_and_unknown_cases() -> None:
    env = ReviewEnv(None)
    event_id, _ = await env.decide()
    verdict = await env.service.decide(event_id, Verdict.FRAUD, reviewer="analyst-01")
    assert verdict.agreed_with_agent is None
    assert verdict.notes is None
    with pytest.raises(CaseNotFoundError):
        await env.service.decide(uuid4(), Verdict.FRAUD, reviewer="analyst-01")
    plain, _ = await env.decide(subject_id="subj-synthetic-0001", device_id="dev-x")
    with pytest.raises(CaseNotFoundError):
        await env.service.suggest(plain, requested_by="analyst-01")


async def test_suggest_needs_an_llm() -> None:
    env = ReviewEnv(None)
    event_id, _ = await env.decide()
    with pytest.raises(RuntimeError, match="AAO_LLM_BACKEND"):
        await env.service.suggest(event_id, requested_by="analyst-01")


def _cites_history(request: LlmRequest) -> str:
    data = json.loads(template_opinion(request))
    data["evidence"].append({"source": "history", "fact": "inventado"})
    return json.dumps(data)


@pytest.mark.parametrize(
    ("llm", "status"),
    [
        (FakeLlm(_cites_history), RunStatus.FAILED),
        (FakeLlm(lambda _r: '{"recommendation": "maybe"}'), RunStatus.FAILED),
        (FakeLlm(refuse=True), RunStatus.REFUSED),
    ],
)
async def test_bad_opinions_are_unavailable(llm: FakeLlm, status: RunStatus) -> None:
    env = ReviewEnv(llm)
    event_id, _ = await env.decide()
    with pytest.raises(OpinionUnavailableError) as raised:
        await env.service.suggest(event_id, requested_by="analyst-01")
    assert raised.value.status is status
    (case,) = await env.service.queue()
    assert case.opinion is None


async def test_history_from_the_lake_is_counts_only(tmp_path: Path) -> None:
    batch = generate(
        LakeConfig(seed=3, subjects=30, events=400, days=5, end_date=date(2026, 12, 15))
    )
    # Give the demo subject and device (which make a manual_review case) some history.
    subject, device = "subj-demo-fraud-flag", "dev-demo-emulator"
    for i in range(5):
        batch.columns["subject_id"][i] = subject
        batch.columns["device_id"][i] = device
    batch.columns["subject_id"][5] = "subj-other"
    batch.columns["device_id"][5] = device
    write_lake(batch, tmp_path)
    llm = FakeLlm(template_opinion)
    env = ReviewEnv(llm, tools=lake_tools(DuckDbLakeReader.open(tmp_path)))
    event_id, _ = await env.decide()
    suggested = await env.service.suggest(event_id, requested_by="analyst-01")
    text = llm.requests[0].messages[0].content.text
    history = json.loads(text)["history"]
    assert history["subject_events_by_use_case"]
    assert history["subject_decisions_by_outcome"] == "unavailable"  # no export in this lake
    assert sum(g["row_count"] for g in history["subject_events_by_use_case"]) == 5
    assert history["device_distinct_subjects"] == 2
    assert subject not in text
    assert device not in text
    assert "label_" not in text
    run = await env.agents.run(suggested.run_id)
    assert run is not None
    assert [s.name for s in run.steps].count("lake_count_by") == 4


async def test_verdicts_reach_the_lake_as_labels_hidden_from_agents(tmp_path: Path) -> None:
    from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
    from orchestrator.application.lake_export import LakeExporter
    from orchestrator.infra.lake import ParquetLakeSink, open_lake
    from orchestrator.ports.lake import REVIEW_VERDICTS

    env = ReviewEnv(FakeLlm(template_opinion))
    event_id, _ = await env.decide()
    await env.service.suggest(event_id, requested_by="analyst-01")
    await env.service.decide(event_id, Verdict.FRAUD, reviewer="analyst-02")
    costs: InMemoryCostLedger = env.costs
    result = await LakeExporter(env.audit, costs, ParquetLakeSink(tmp_path)).export()
    assert result.rows[REVIEW_VERDICTS] == 1
    row = (
        open_lake(tmp_path)
        .execute(
            "SELECT event_id, reviewer, agent_recommendation, label_verdict FROM review_verdicts"
        )
        .fetchall()
    )
    assert row == [(str(event_id), "analyst-02", "fraud", "fraud")]
    reader = DuckDbLakeReader.open(tmp_path)
    assert "label_verdict" not in reader.schema()["review_verdicts"]
    assert "agent_recommendation" in reader.schema()["review_verdicts"]


async def test_lake_without_tables_means_no_history(tmp_path: Path) -> None:
    import duckdb

    llm = FakeLlm(template_opinion)
    env = ReviewEnv(llm, tools=lake_tools(DuckDbLakeReader(duckdb.connect())))
    event_id, _ = await env.decide()
    await env.service.suggest(event_id, requested_by="analyst-01")
    assert json.loads(llm.requests[0].messages[0].content.text)["history"] == "unavailable"


async def test_internal_consumer_must_be_registered() -> None:
    from orchestrator.adapters.consumer_registry_memory import InMemoryConsumerRegistry

    env = ReviewEnv(FakeLlm(template_opinion))
    event_id, _ = await env.decide()
    env.service.consumers = InMemoryConsumerRegistry()
    with pytest.raises(RuntimeError, match="risk-platform"):
        await env.service.suggest(event_id, requested_by="analyst-01")


def test_fake_backend_has_a_template_per_agent() -> None:
    from orchestrator.bootstrap import fake_answer
    from orchestrator.domain.llm import LlmMessage
    from orchestrator.domain.pii import mask
    from orchestrator.ports.llm import LlmUnavailableError

    request = LlmRequest(
        purpose="unknown-agent",
        system=mask("s"),
        messages=(LlmMessage(role="user", content=mask("u")),),
    )
    with pytest.raises(LlmUnavailableError, match="unknown-agent"):
        fake_answer(request)


async def test_history_lists_the_subjects_earlier_decisions_without_ids() -> None:
    env = ReviewEnv(None)
    first, first_outcome = await env.decide()
    await env.service.decide(first, Verdict.FRAUD, reviewer="analyst-01")
    other_device, _ = await env.decide(device_id="dev-synthetic-0001")
    await env.decide(subject_id="subj-synthetic-0002", device_id="dev-demo-emulator")
    case_id, outcome = await env.decide()
    assert first_outcome == outcome == "manual_review"

    history = await env.service.history(case_id)
    assert [item.event_id for item in history.items] == [other_device, first]
    newest, oldest = history.items
    assert newest.same_device is False
    assert oldest.same_device is True
    assert oldest.verdict is Verdict.FRAUD
    assert newest.verdict is None
    assert history.summary.decisions == 2
    assert history.summary.verdicts == {"fraud": 1}
    assert history.summary.devices == 2
    assert not history.truncated
    dumped = history.model_dump_json()
    assert "subj-demo-fraud-flag" not in dumped
    assert "dev-demo-emulator" not in dumped

    short = await env.service.history(case_id, limit=1)
    assert [item.event_id for item in short.items] == [other_device]
    assert short.truncated


async def test_history_and_breakdown_only_for_pending_cases() -> None:
    env = ReviewEnv(None)
    case_id, _ = await env.decide()
    breakdown = await env.service.score_breakdown(case_id)
    assert breakdown is not None
    (case,) = await env.service.queue()
    assert breakdown.score == case.score
    assert {c.reason_code for c in breakdown.contributions} <= set(case.reason_codes)
    await env.service.decide(case_id, Verdict.LEGITIMATE, reviewer="analyst-01")
    with pytest.raises(CaseNotFoundError):
        await env.service.history(case_id)
    with pytest.raises(CaseNotFoundError):
        await env.service.score_breakdown(uuid4())
