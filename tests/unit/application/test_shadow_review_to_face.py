"""policy-v5 in shadow of v4: reviews replaced by face are their own divergence (ADR-0031)."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from orchestrator.application.shadow_report import ShadowCriteria, build_report, render_markdown
from orchestrator.domain.enums import UseCase
from orchestrator.domain.face_instead_of_review import FACE_INSTEAD_OF_REVIEW
from orchestrator.domain.otp_suspension import BUREAU_SELFIE_WITHOUT_FACE
from orchestrator.domain.shadow import DivergenceKind, divergence_kind, payload_divergence
from orchestrator.infra.lake import open_lake
from tests.factories import make_context, make_event
from tests.unit.application.test_face_instead_of_review import POLICY_V5, RISKY_DEVICE
from tests.unit.application.test_shadow_report import POLICY_V4, _at, _event, _export, _runtime

REVIEW = ("manual_review", 0, None)
FACE = ("step_up", "high", "face_biometrics")
SELFIE = ("step_up", "high", "face_bureau_match")


@pytest.mark.parametrize(
    ("active", "shadow", "reasons", "expected"),
    [
        (REVIEW, FACE, (FACE_INSTEAD_OF_REVIEW,), DivergenceKind.REVIEW_TO_FACE),
        (REVIEW, SELFIE, ("DEVICE_NEW", BUREAU_SELFIE_WITHOUT_FACE), DivergenceKind.REVIEW_TO_FACE),
        # Without an approved rule's reason code, a review turned into face is more permissive.
        (REVIEW, FACE, ("DEVICE_NEW",), DivergenceKind.MORE_PERMISSIVE),
        # Only HIGH face, only from a review.
        (REVIEW, ("step_up", "substantial", "otp_sms"), (FACE_INSTEAD_OF_REVIEW,), "mp"),
        (REVIEW, ("step_up", "high", "otp_sms"), (FACE_INSTEAD_OF_REVIEW,), "mp"),
        (REVIEW, ("allow", None, None), (FACE_INSTEAD_OF_REVIEW,), "mp"),
        (("deny", 0, None), FACE, (FACE_INSTEAD_OF_REVIEW,), "mp"),
        # Not laxer: the usual kinds.
        (FACE, FACE, (FACE_INSTEAD_OF_REVIEW,), DivergenceKind.NONE),
        (FACE, REVIEW, (FACE_INSTEAD_OF_REVIEW,), DivergenceKind.STRICTER),
    ],
)
def test_review_to_face_needs_an_approved_rule(
    active: Any, shadow: Any, reasons: tuple[str, ...], expected: Any
) -> None:
    want = DivergenceKind.MORE_PERMISSIVE if expected == "mp" else expected
    assert divergence_kind(active, shadow, shadow_reasons=reasons) is want


def test_the_payload_carries_the_shadow_reason_codes() -> None:
    decision = {"outcome": "manual_review", "required_assurance": 0, "selected_factor": None}
    shadow = {
        "outcome": "step_up",
        "required_assurance": "high",
        "selected_factor": "face_biometrics",
        "reason_codes": ["DEVICE_EMULATOR", FACE_INSTEAD_OF_REVIEW],
    }
    payload = {"decision": decision, "shadow": shadow}
    assert payload_divergence(payload) is DivergenceKind.REVIEW_TO_FACE
    payload = {"decision": decision, "shadow": {**shadow, "reason_codes": None}}
    assert payload_divergence(payload) is DivergenceKind.MORE_PERMISSIVE


def _credit(subject: str) -> Any:
    return make_event(
        use_case=UseCase.CREDIT_REQUEST,
        context=make_context(use_case=UseCase.CREDIT_REQUEST),
        subject_id=subject,
        device_id=RISKY_DEVICE,
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


async def test_v5_in_shadow_replaces_reviews_without_failing_the_criterion(
    tmp_path: Path,
) -> None:
    runtime = _runtime(POLICY_V4, POLICY_V5)
    # From day 3 on (2026-12-18), the face bureau is priced: the selfie can be offered.
    for day in range(3, 18):
        await _at(runtime, day, _event(UseCase.LOGIN))
    await _at(runtime, 3.1, _credit("subj-demo-bureau-checked"))  # F
    await _at(runtime, 3.2, _credit("subj-synthetic-0001"))  # not bureau-checked: review stays
    await _at(runtime, 3.3, _event(UseCase.PROFILE_CHANGE, "subj-demo-no-face"))  # C
    await _export(runtime, tmp_path)

    report = build_report(open_lake(tmp_path), ShadowCriteria(review_capacity_per_day=5))
    assert report.kinds["review_to_face"] == 2
    assert report.kinds["more_permissive"] == 0
    assert report.replaced_reviews == 2
    assert report.replaced_reviews_by_reason == {
        BUREAU_SELFIE_WITHOUT_FACE: 1,
        FACE_INSTEAD_OF_REVIEW: 1,
    }
    assert len(report.review_to_face_examples) == 2
    assert report.added_reviews == 0
    criterion = next(c for c in report.criteria if c.name == "no_more_permissive")
    assert criterion.passed
    assert "2 reviews replaced by face apart" in criterion.detail
    assert report.promotable
    credit = next(u for u in report.by_use_case if u.use_case == "credit_request")
    assert credit.kinds["review_to_face"] == 1
    assert credit.shadow_factor_cost_brl > credit.active_factor_cost_brl
    text = render_markdown(report)
    assert "## Manual reviews the shadow would replace with face (ADR-0031)" in text
    assert "- 2 decisions (0.1/day)" in text
    assert report.review_to_face_examples[0] in text
