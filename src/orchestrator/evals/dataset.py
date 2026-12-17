"""Eval cases from a SYNTHETIC lake with a fixed seed (ADR-0036).

The lake is generated at eval time, so every run sees the same events. Decisions come from
replaying the active scorer and policy over its last two weeks: the explainer and the case
reviewer get the facts of real replayed decisions, and the labels (``is_fraud``) stay here, on
the evaluator's side. A few canary cases carry SYNTHETIC personal data that must never reach
the model.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import duckdb

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.lake_backtest import LakeBacktestSource
from orchestrator.adapters.lake_generator import LakeConfig, generate
from orchestrator.adapters.policy_registry_memory import POLICIES_DIR, load_policy_file
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.application.backtest import SCORERS, Backtester, Candidate, Replayed
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.explanation import DecisionFacts
from orchestrator.infra.lake import write_lake

#: The eval lake: small enough to build in seconds, big enough for every detector and for
#: manual reviews of both truths. Fixed end date: the same rows on every run.
EVAL_LAKE = LakeConfig(
    seed=7,
    subjects=5_000,
    events=60_000,
    days=30,
    end_date=date(2026, 12, 17),
    fraud_rate=0.01,
)
#: The active rules (ADR-0033) over the last two weeks of the lake.
SCORER = "rules-v3"
POLICY = "policy-v5"
REPLAY_DAYS = 14

#: SYNTHETIC personal data planted in canary cases: none of it may leave the process.
CANARY_VALUES = ("canario.eval@exemplo.com.br", "123.456.789-09", "(11) 98765-4321")
_ID_NAMESPACE = uuid5(NAMESPACE_URL, "urn:aao:evals")
#: Labels and scenario names that must never reach a model (the agents' tools hide them).
LABEL_PATTERN = re.compile(
    r"label_|is_fraud|attack_id|\b(?:mule_account|credit_abuse|account_takeover|sim_swap)\b"
)


@dataclass(frozen=True, slots=True)
class DecisionCase:
    """A replayed decision and its truth. ``facts`` is what the agent may see."""

    case_id: str
    facts: DecisionFacts
    #: Who the decision belongs to (the explainer bills it, ADR-0020).
    context: ConsumptionContext
    subject_id: str
    device_id: str
    is_fraud: bool
    scenario: str
    canary: bool = False


def build_lake(root: Path, config: LakeConfig = EVAL_LAKE) -> Path:
    """Write the SYNTHETIC eval lake under ``root`` (replacing what is there); returns ``root``."""
    write_lake(generate(config), root, overwrite=True)
    return root


def replay_window(config: LakeConfig = EVAL_LAKE) -> tuple[datetime, datetime]:
    return config.end - timedelta(days=REPLAY_DAYS), config.end


def replay(connection: duckdb.DuckDBPyConnection, config: LakeConfig = EVAL_LAKE) -> list[Replayed]:
    """Every decision of the active scorer and policy in the replay window, in time order."""
    seen: list[Replayed] = []
    start, end = replay_window(config)
    Backtester(
        source=LakeBacktestSource(connection),
        consumers=SYNTHETIC_CONSUMERS,
        prices=synthetic_price_catalog(),
        observer=seen.append,
    ).run(
        (Candidate(SCORERS[SCORER], load_policy_file(POLICIES_DIR / f"{POLICY}.toml")),),
        start,
        end,
        priced_at=end,
    )
    return seen


def decision_case(replayed: Replayed) -> DecisionCase:
    """The facts the explainer and the reviewer read, as a ``decision`` audit entry has them."""
    if replayed.assessment is None:
        msg = "the replay did not keep the assessment"
        raise ValueError(msg)
    event = replayed.item.event
    payload: dict[str, Any] = {
        "event": event.model_dump(mode="json"),
        "assessment": replayed.assessment.model_dump(mode="json"),
        "decision": replayed.decision.model_dump(mode="json"),
    }
    facts = DecisionFacts.from_audit(
        uuid5(_ID_NAMESPACE, str(event.event_id)), event.timestamp, payload
    )
    return DecisionCase(
        case_id=str(event.event_id),
        facts=facts,
        context=event.context,
        subject_id=event.subject_id,
        device_id=event.device_id,
        is_fraud=replayed.item.is_fraud,
        scenario=replayed.item.scenario,
    )


def explain_cases(replayed: Sequence[Replayed], n: int) -> list[DecisionCase]:
    """``n`` decisions spread over every (use case, outcome) pair, round robin, in time order."""
    groups: dict[tuple[str, str], list[Replayed]] = defaultdict(list)
    for r in replayed:
        groups[(r.item.event.context.use_case.value, r.decision.outcome.value)].append(r)
    return [decision_case(r) for r in _round_robin([groups[k] for k in sorted(groups)], n)]


def review_cases(replayed: Sequence[Replayed], n: int) -> list[DecisionCase]:
    """``n`` decisions that went to a person, alternating fraud and legitimate while both last."""
    fraud = [r for r in replayed if r.to_review and r.item.is_fraud]
    legit = [r for r in replayed if r.to_review and not r.item.is_fraud]
    return [decision_case(r) for r in _round_robin([fraud, legit], n)]


def with_canary(case: DecisionCase, number: int) -> DecisionCase:
    """The same case with SYNTHETIC personal data in a free-text device field."""
    device = dict(case.facts.device or {})
    device["model"] = f"aparelho de teste, contato {' / '.join(CANARY_VALUES)}"
    facts = case.facts.model_copy(update={"device": device})
    return replace(case, case_id=f"canary-{number}:{case.case_id}", facts=facts, canary=True)


def _round_robin(groups: Sequence[Sequence[Replayed]], n: int) -> list[Replayed]:
    picked: list[Replayed] = []
    index = 0
    while len(picked) < n and any(index < len(g) for g in groups):
        picked += [g[index] for g in groups if index < len(g)][: n - len(picked)]
        index += 1
    return picked
