"""Customers without a face in the backtest (ADR-0032, decision D-i): the face enrollment
rule (ADR-0027) and the bureau selfie (ADR-0031, decision C) become measurable."""

import dataclasses
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.application.backtest import (
    SCORERS,
    Backtester,
    BacktestReport,
    Candidate,
    Metrics,
    render_markdown,
)
from orchestrator.domain.attack_matrix import (
    ATTACK_MATRIX_V2,
    ATTACK_MATRIX_V3,
    AttackMatrix,
)
from orchestrator.domain.enums import FactorType, UseCase
from orchestrator.domain.factors import FACE_BUREAU_SPEC, FactorSpec
from orchestrator.ports.backtest import LabeledEvent
from tests.unit.application.test_backtest import START, _aged, _item, _Source
from tests.unit.application.test_face_instead_of_review import POLICY_V5
from tests.unit.application.test_provider_calls import POLICY_V4

PROFILE = UseCase.PROFILE_CHANGE
#: After the face bureau joined the price catalog (2026-12-17).
PRICED = datetime(2026, 12, 20, tzinfo=UTC)
SINCE = START - timedelta(days=30)


def _on(hour: int, *, face: bool = True, **kwargs: object) -> LabeledEvent:
    item = _item(hour, use_case=PROFILE, **kwargs)  # type: ignore[arg-type]
    event = item.event.model_copy(update={"event_id": UUID(int=hour, version=4)})
    return dataclasses.replace(item, event=event, face_enrolled=face)


ITEMS = [
    _on(1, face=False, subject_id="subj-nf"),  # an old customer without a face
    _on(2, face=False, subject_id="subj-nf"),  # the same, after the selfie enrolled the face
    _on(3, face=False, fraud=True, scenario="account_takeover", subject_id="subj-x", attack="a"),
    _on(4, face=False, fraud=True, scenario="mule_account", subject_id="subj-m", attack="m"),
    # A new account always has a face (ADR-0032), whatever the lake says.
    _on(5, face=False, subject_id="subj-new", signals=_aged(5)),
]


def _run(
    matrix: AttackMatrix = ATTACK_MATRIX_V3,
    priced_at: datetime = PRICED,
    spec: FactorSpec = FACE_BUREAU_SPEC,
) -> BacktestReport:
    backtester = Backtester(
        _Source(ITEMS),
        SYNTHETIC_CONSUMERS,
        synthetic_price_catalog(),
        attack_matrix=matrix,
        face_bureau_since=SINCE,
        bureau_spec=spec,
    )
    candidates = [Candidate(SCORERS["rules-v1"], p) for p in (POLICY_V4, POLICY_V5)]
    return backtester.run(candidates, START, START + timedelta(days=1), priced_at=priced_at)


def _overall(report: BacktestReport) -> tuple[Metrics, Metrics]:
    before, after = (c.overall for c in report.candidates)
    return before, after


def test_v4_sends_a_customer_without_a_face_to_review() -> None:
    before, _ = _overall(_run())
    assert (before.face_not_enrolled_reviews, before.legit_face_not_enrolled_reviews) == (4, 2)
    assert (before.legit_review, before.fraud_review) == (2, 2)
    assert before.bureau_selfies == 0
    assert before.legit_step_up_factors == {"face_biometrics": 1}  # the new account
    assert before.fraud_stopped == 2  # a review stops


def test_v5_asks_for_a_bureau_selfie_that_enrolls_the_face() -> None:
    before, after = _overall(_run())
    assert after.face_not_enrolled_reviews == 0
    assert (after.bureau_selfies, after.legit_bureau_selfies) == (3, 1)
    # The customer's selfie passed and enrolled the face: face 1:1 next time.
    assert after.legit_step_up_factors == {"face_bureau_match": 1, "face_biometrics": 2}
    assert after.legit_review == 0
    # The takeover fails the selfie (to review); the mule's owner passes it.
    assert after.bureau_selfie_failures == 1
    assert after.fraud_step_up_factors == {"face_bureau_match": 2}
    assert after.fraud_stopped == 1
    assert after.factor_cost_brl - before.factor_cost_brl > Decimal("2.70")  # 3 x 0.90 / 0.97
    text = render_markdown(_run())
    assert "Bureau selfies (no enrolled face)" in text
    assert "Reviews for no enrolled face" in text


def test_the_mule_defeats_the_selfie_only_from_matrix_v3() -> None:
    assert not ATTACK_MATRIX_V3.resists("mule_account", FactorType.FACE_BUREAU)
    assert ATTACK_MATRIX_V3.resists("account_takeover", FactorType.FACE_BUREAU)
    assert ATTACK_MATRIX_V3.resists("credit_abuse", FactorType.FACE_BUREAU)
    checked = ATTACK_MATRIX_V3.defeated_if_bureau_checked
    assert checked == ATTACK_MATRIX_V2.defeated_if_bureau_checked
    _, after = _overall(_run(ATTACK_MATRIX_V2))
    assert after.fraud_stopped == 2  # v2 never judged the selfie: it counted as resisting


def test_no_price_for_the_bureau_keeps_the_review() -> None:
    """Before the face bureau joined the price catalog, v5 behaves as v4."""
    before, after = _overall(_run(priced_at=START))
    assert after.bureau_selfies == 0
    assert after.face_not_enrolled_reviews == before.face_not_enrolled_reviews == 4


def test_a_customer_who_fails_the_selfie_for_good_keeps_no_face() -> None:
    hopeless = FACE_BUREAU_SPEC.model_copy(update={"expected_success_rate": 0.01})
    _, after = _overall(_run(spec=hopeless))
    assert after.bureau_selfie_failures == 4  # the customer twice, takeover and mule
    assert (after.bureau_selfies, after.legit_bureau_selfies) == (4, 2)
