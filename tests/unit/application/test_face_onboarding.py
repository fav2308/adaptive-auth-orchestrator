"""A new account must have a bureau-checked face (ADR-0032)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from orchestrator.adapters.factor_simulators import BiometricsSimulator
from orchestrator.bootstrap import build_decision_service
from orchestrator.config import Settings
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome
from orchestrator.domain.face_onboarding import (
    NEW_ACCOUNT_FACE_INCONSISTENT,
    flag,
    inconsistent,
    is_new_account,
    review_new_account_without_face,
)
from orchestrator.domain.factor_results import FaceEnrollment
from orchestrator.domain.otp_suspension import BUREAU_SELFIE_WITHOUT_FACE, FACE_NOT_ENROLLED
from tests.unit.application.test_bureau_selfie import _at, _decide
from tests.unit.application.test_face_instead_of_review import POLICY_V5, _credit
from tests.unit.application.test_provider_calls import POLICY_V4, _profile_change, _runtime

SINCE = datetime(2026, 12, 17, tzinfo=UTC)
#: ``subj-demo-new-account`` is 5 days old: on 2026-12-25 it was opened after the go-live.
LATER = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
NEW = "subj-demo-new-account"
CHECKED = FaceEnrollment(enrolled=True, bureau_checked_at=SINCE)


# -- domain ---------------------------------------------------------------------------------
def test_a_new_account_is_opened_since_the_go_live() -> None:
    assert is_new_account(5, LATER, SINCE)
    assert is_new_account(8, SINCE + timedelta(days=8), SINCE)  # opened on the day
    assert not is_new_account(9, SINCE + timedelta(days=8), SINCE)
    assert not is_new_account(None, LATER, SINCE)  # bureau down: unknown, not new
    assert not is_new_account(5, LATER, None)  # no go-live configured


def test_only_an_answered_lookup_of_a_new_account_is_inconsistent() -> None:
    assert inconsistent(FaceEnrollment(enrolled=False), new_account=True)
    assert inconsistent(FaceEnrollment(enrolled=True), new_account=True)
    assert not inconsistent(CHECKED, new_account=True)
    assert not inconsistent(None, new_account=True)  # no answer: the usual rules
    assert not inconsistent(FaceEnrollment(enrolled=False), new_account=False)


def test_the_decisions() -> None:
    face = Decision(
        event_id=uuid4(),
        outcome=Outcome.STEP_UP,
        required_assurance=AssuranceLevel.HIGH,
        selected_factor=FactorType.FACE_BIOMETRICS,
        policy_version="policy-v5",
        reason_codes=("DEVICE_NEW",),
    )
    review = review_new_account_without_face(face)
    assert (review.outcome, review.selected_factor) == (Outcome.MANUAL_REVIEW, None)
    assert review.reason_codes == ("DEVICE_NEW", NEW_ACCOUNT_FACE_INCONSISTENT)
    flagged = flag(face)
    assert flagged.outcome is Outcome.STEP_UP
    assert flag(flagged).reason_codes == ("DEVICE_NEW", NEW_ACCOUNT_FACE_INCONSISTENT)


def test_the_go_live_is_configurable() -> None:
    assert Settings().face_onboarding_since == SINCE
    assert Settings(face_onboarding_since=None).face_onboarding_since is None
    service = build_decision_service(Settings(face_onboarding_since=LATER), journal=None)
    assert service.face_onboarding_since == LATER


# -- decision service -----------------------------------------------------------------------
def _with_faces(policy: Any, **faces: Any) -> Any:
    runtime = _at(_runtime(policy), LATER)
    runtime.decisions.enricher.face = BiometricsSimulator(**faces)
    return runtime


@pytest.mark.parametrize("policy", [POLICY_V4, POLICY_V5])
async def test_a_new_account_without_a_face_goes_to_review_never_to_a_selfie(policy: Any) -> None:
    runtime = _with_faces(policy, not_enrolled=frozenset({NEW}))
    decision, payload = await _decide(runtime, _profile_change(NEW))
    assert decision["outcome"] == "manual_review"
    assert decision["challenge_id"] is None
    assert decision["reason_codes"][-1] == NEW_ACCOUNT_FACE_INCONSISTENT
    assert BUREAU_SELFIE_WITHOUT_FACE not in decision["reason_codes"]
    assert FACE_NOT_ENROLLED not in decision["reason_codes"]
    assert payload["face_onboarding"] == {
        "since": SINCE.isoformat(),
        "new_account": True,
        "inconsistent": True,
    }
    assert "bureau_selfie" not in payload


async def test_an_old_account_without_a_face_still_takes_the_selfie() -> None:
    runtime = _with_faces(POLICY_V5, not_enrolled=frozenset({"subj-demo-no-face"}))
    decision, payload = await _decide(runtime, _profile_change("subj-demo-no-face"))
    assert decision["selected_factor"] == "face_bureau_match"
    assert payload["face_onboarding"]["new_account"] is False
    assert payload["face_onboarding"]["inconsistent"] is False


async def test_a_new_account_with_a_face_not_checked_is_flagged() -> None:
    runtime = _with_faces(POLICY_V5)  # enrolled, never checked against the bureau
    decision, payload = await _decide(runtime, _profile_change(NEW))
    assert decision["selected_factor"] == "face_biometrics"  # the challenge still decides
    assert decision["reason_codes"][-1] == NEW_ACCOUNT_FACE_INCONSISTENT
    assert payload["face_onboarding"]["inconsistent"] is True

    consistent = _with_faces(POLICY_V5, bureau_checked={NEW: SINCE})
    decision, payload = await _decide(consistent, _profile_change(NEW))
    assert NEW_ACCOUNT_FACE_INCONSISTENT not in decision["reason_codes"]
    assert payload["face_onboarding"]["inconsistent"] is False


async def test_credit_keeps_the_review_and_says_why() -> None:
    runtime = _with_faces(POLICY_V5)
    decision, payload = await _decide(runtime, _credit(NEW))
    assert decision["outcome"] == "manual_review"
    assert decision["reason_codes"][-1] == NEW_ACCOUNT_FACE_INCONSISTENT
    assert payload["face_instead_of_review"] == {"applied": False}

    checked = _with_faces(POLICY_V5, bureau_checked={NEW: SINCE})
    decision, _ = await _decide(checked, _credit(NEW))
    assert (decision["outcome"], decision["selected_factor"]) == ("step_up", "face_biometrics")


async def test_no_answer_or_no_go_live_changes_nothing() -> None:
    down = _with_faces(POLICY_V5, failing_keys=frozenset({NEW}))
    decision, payload = await _decide(down, _profile_change(NEW))
    assert decision["selected_factor"] == "face_biometrics"  # no answer keeps the face
    assert NEW_ACCOUNT_FACE_INCONSISTENT not in decision["reason_codes"]
    assert payload["face_onboarding"]["inconsistent"] is False

    off = _with_faces(POLICY_V5, not_enrolled=frozenset({NEW}))
    off.decisions.face_onboarding_since = None
    decision, payload = await _decide(off, _profile_change(NEW))
    assert decision["selected_factor"] == "face_bureau_match"  # as before ADR-0032
    assert payload["face_onboarding"] is None


async def test_the_shadow_applies_it_too() -> None:
    runtime = _at(_runtime(POLICY_V4, shadow=POLICY_V5), LATER)
    runtime.decisions.enricher.face = BiometricsSimulator(not_enrolled=frozenset({NEW}))
    _, payload = await _decide(runtime, _profile_change(NEW))
    assert payload["shadow"]["outcome"] == "manual_review"
    assert payload["shadow"]["reason_codes"][-1] == NEW_ACCOUNT_FACE_INCONSISTENT
    assert payload["shadow"]["face_onboarding"]["inconsistent"] is True
