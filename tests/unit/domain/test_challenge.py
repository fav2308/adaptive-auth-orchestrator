from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from orchestrator.domain.challenge import (
    DEFAULT_TTL,
    AttemptKind,
    AttemptResult,
    Challenge,
    ChallengeError,
    ChallengeStatus,
    FactorAttempt,
    derive_state,
    ensure_can_dispatch,
    ensure_can_verify,
    final_outcome,
)
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, UseCase
from tests.factories import EVENT_ID, FIXED_NOW, make_context

CHALLENGE_ID = UUID("00000000-0000-4000-8000-0000000000c1")
K, R, F = AttemptKind, AttemptResult, FactorType


def make_challenge(**overrides: Any) -> Challenge:
    data: dict[str, Any] = {
        "challenge_id": CHALLENGE_ID,
        "event_id": EVENT_ID,
        "context": make_context(),
        "subject_id": "subj-1",
        "required_assurance": AssuranceLevel.SUBSTANTIAL,
        "initial_factor": F.OTP_WHATSAPP,
        "created_at": FIXED_NOW,
        "expires_at": FIXED_NOW + DEFAULT_TTL,
    }
    data.update(overrides)
    return Challenge(**data)


def attempts(*specs: tuple[AttemptKind, FactorType, AttemptResult]) -> list[FactorAttempt]:
    return [
        FactorAttempt(
            challenge_id=CHALLENGE_ID,
            seq=i,
            kind=kind,
            factor=factor,
            result=result,
            occurred_at=FIXED_NOW + timedelta(seconds=i),
            provider_reference=f"otp-{i}" if result is R.SENT else None,
        )
        for i, (kind, factor, result) in enumerate(specs, start=1)
    ]


SENT = (K.DISPATCH, F.OTP_WHATSAPP, R.SENT)
WRONG = (K.VERIFY, F.OTP_WHATSAPP, R.REJECTED)
OK = (K.VERIFY, F.OTP_WHATSAPP, R.PASSED)
NOW = FIXED_NOW + timedelta(minutes=1)


# --- model invariants -------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"required_assurance": AssuranceLevel.NONE},
        {"initial_factor": F.PASSIVE},
        {"expires_at": FIXED_NOW},
        {"max_attempts": 0},
    ],
)
def test_invalid_challenge_is_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make_challenge(**overrides)


def test_challenge_exposes_use_case() -> None:
    assert make_challenge().use_case is UseCase.LOGIN


@pytest.mark.parametrize(
    ("kind", "factor", "result"),
    [
        (K.DISPATCH, F.OTP_SMS, R.PASSED),  # result of another kind
        (K.VERIFY, F.OTP_SMS, R.SENT),
        (K.FALLBACK, F.OTP_SMS, R.REJECTED),
        (K.DISPATCH, F.FACE_BIOMETRICS, R.SENT),  # biometrics are not dispatched
        (K.VERIFY, F.PASSIVE, R.PASSED),
    ],
)
def test_invalid_attempt_is_rejected(
    kind: AttemptKind, factor: FactorType, result: AttemptResult
) -> None:
    with pytest.raises(ValidationError):
        attempts((kind, factor, result))


def test_sent_dispatch_requires_provider_reference() -> None:
    with pytest.raises(ValidationError, match="provider reference"):
        FactorAttempt(
            challenge_id=CHALLENGE_ID,
            seq=1,
            kind=K.DISPATCH,
            factor=F.OTP_SMS,
            result=R.SENT,
            occurred_at=FIXED_NOW,
        )


def test_attempt_is_immutable() -> None:
    (attempt,) = attempts(SENT)
    with pytest.raises(ValidationError):
        attempt.result = R.DELIVERY_FAILED


# --- billing (item A) ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spec", "billable"),
    [
        ((K.DISPATCH, F.OTP_SMS, R.SENT), True),
        ((K.DISPATCH, F.OTP_SMS, R.DELIVERY_FAILED), False),
        ((K.VERIFY, F.OTP_SMS, R.REJECTED), False),  # OTP is billed on send, not on answer
        ((K.VERIFY, F.FACE_BIOMETRICS, R.PASSED), True),
        ((K.VERIFY, F.FACE_BIOMETRICS, R.REJECTED), True),
        ((K.VERIFY, F.FACE_BIOMETRICS, R.PROVIDER_ERROR), False),
        ((K.VERIFY, F.TRANSACTIONAL_PASSWORD, R.PASSED), False),
        ((K.FALLBACK, F.OTP_SMS, R.SWITCHED), False),
    ],
)
def test_only_effective_results_are_billable(
    spec: tuple[AttemptKind, FactorType, AttemptResult], billable: bool
) -> None:
    (attempt,) = attempts(spec)
    assert attempt.billable is billable


# --- state derivation ---------------------------------------------------------------------


def test_fresh_challenge_is_pending() -> None:
    state = derive_state(make_challenge(), [], NOW)
    assert state.status is ChallengeStatus.PENDING
    assert state.active_factor is F.OTP_WHATSAPP
    assert not state.dispatched
    assert state.remaining_attempts == 3
    assert state.next_seq == 1
    assert not state.is_terminal


def test_correct_answer_passes() -> None:
    state = derive_state(make_challenge(), attempts(SENT, WRONG, OK), NOW)
    assert state.status is ChallengeStatus.PASSED
    assert state.rejected_attempts == 1
    assert state.reason_codes == ("CHALLENGE_PASSED",)
    assert final_outcome(make_challenge(), state) is Outcome.ALLOW


def test_attempts_are_replayed_in_seq_order() -> None:
    log = attempts(SENT, WRONG, OK)
    state = derive_state(make_challenge(), reversed(log), NOW)
    assert state.status is ChallengeStatus.PASSED


def test_three_wrong_answers_fail() -> None:
    state = derive_state(make_challenge(), attempts(SENT, WRONG, WRONG, WRONG), NOW)
    assert state.status is ChallengeStatus.FAILED
    assert state.remaining_attempts == 0
    assert state.reason_codes == ("CHALLENGE_MAX_ATTEMPTS",)


@pytest.mark.parametrize(
    ("use_case", "outcome"),
    [
        (UseCase.LOGIN, Outcome.DENY),
        (UseCase.PIX, Outcome.DENY),
        (UseCase.PROFILE_CHANGE, Outcome.DENY),
        (UseCase.CREDIT_REQUEST, Outcome.MANUAL_REVIEW),
    ],
)
def test_failure_fails_safe_by_use_case(use_case: UseCase, outcome: Outcome) -> None:
    challenge = make_challenge(context=make_context(use_case=use_case))
    state = derive_state(challenge, attempts(SENT, WRONG, WRONG, WRONG), NOW)
    assert final_outcome(challenge, state) is outcome


def test_provider_error_does_not_consume_attempts() -> None:
    error = (K.VERIFY, F.OTP_WHATSAPP, R.PROVIDER_ERROR)
    state = derive_state(make_challenge(), attempts(SENT, error, error, error), NOW)
    assert state.status is ChallengeStatus.PENDING
    assert state.remaining_attempts == 3


def test_pending_challenge_expires_after_ttl() -> None:
    challenge = make_challenge()
    state = derive_state(challenge, attempts(SENT), challenge.expires_at)
    assert state.status is ChallengeStatus.EXPIRED
    assert state.reason_codes == ("CHALLENGE_EXPIRED",)
    assert final_outcome(challenge, state) is Outcome.DENY


def test_passed_challenge_does_not_expire_later() -> None:
    challenge = make_challenge()
    state = derive_state(challenge, attempts(SENT, OK), challenge.expires_at + DEFAULT_TTL)
    assert state.status is ChallengeStatus.PASSED


def test_pending_has_no_final_outcome() -> None:
    challenge = make_challenge()
    assert final_outcome(challenge, derive_state(challenge, [], NOW)) is None


def test_delivery_failure_then_fallback_switches_factor() -> None:
    log = attempts(
        (K.DISPATCH, F.OTP_WHATSAPP, R.DELIVERY_FAILED),
        (K.FALLBACK, F.OTP_SMS, R.SWITCHED),
        (K.DISPATCH, F.OTP_SMS, R.SENT),
        (K.VERIFY, F.OTP_SMS, R.PASSED),
    )
    state = derive_state(make_challenge(), log, NOW)
    assert state.status is ChallengeStatus.PASSED
    assert state.active_factor is F.OTP_SMS
    assert state.dispatch_reference == "otp-3"
    assert state.unavailable_factors == frozenset({F.OTP_WHATSAPP})


def test_fallback_resets_dispatch_but_keeps_rejections() -> None:
    log = attempts(
        SENT,
        WRONG,
        (K.FALLBACK, F.OTP_SMS, R.SWITCHED),
    )
    state = derive_state(make_challenge(), log, NOW)
    assert not state.dispatched
    assert state.dispatch_reference is None
    assert state.rejected_attempts == 1


def test_exhausted_fallback_fails() -> None:
    log = attempts(
        (K.DISPATCH, F.OTP_WHATSAPP, R.DELIVERY_FAILED),
        (K.FALLBACK, F.OTP_WHATSAPP, R.EXHAUSTED),
    )
    state = derive_state(make_challenge(), log, NOW)
    assert state.status is ChallengeStatus.FAILED
    assert state.reason_codes == ("CHALLENGE_NO_FACTOR_AVAILABLE",)


# --- corrupted logs are refused -----------------------------------------------------------


def test_gap_in_seq_is_refused() -> None:
    log = attempts(SENT, WRONG)
    with pytest.raises(ValueError, match="gap or duplicate"):
        derive_state(make_challenge(), log[1:], NOW)


def test_attempt_of_other_challenge_is_refused() -> None:
    (attempt,) = attempts(SENT)
    other = attempt.model_copy(update={"challenge_id": UUID(int=7)})
    with pytest.raises(ValueError, match="another challenge"):
        derive_state(make_challenge(), [other], NOW)


def test_attempt_after_terminal_state_is_refused() -> None:
    with pytest.raises(ValueError, match="after the challenge was passed"):
        derive_state(make_challenge(), attempts(SENT, OK, OK), NOW)


def test_attempt_after_expiry_is_refused() -> None:
    challenge = make_challenge(expires_at=FIXED_NOW + timedelta(seconds=1))
    with pytest.raises(ValueError, match="after the challenge expired"):
        derive_state(challenge, attempts(SENT), NOW)


def test_attempt_with_inactive_factor_is_refused() -> None:
    with pytest.raises(ValueError, match="active factor"):
        derive_state(make_challenge(), attempts((K.DISPATCH, F.OTP_SMS, R.SENT)), NOW)


# --- guards -------------------------------------------------------------------------------


def _code(exc: pytest.ExceptionInfo[ChallengeError]) -> str:
    return exc.value.code


def test_verify_requires_dispatch_for_otp() -> None:
    state = derive_state(make_challenge(), [], NOW)
    with pytest.raises(ChallengeError) as exc:
        ensure_can_verify(state, F.OTP_WHATSAPP)
    assert _code(exc) == "CHALLENGE_NOT_DISPATCHED"


def test_verify_accepts_dispatched_active_factor() -> None:
    ensure_can_verify(derive_state(make_challenge(), attempts(SENT), NOW), F.OTP_WHATSAPP)


def test_password_verifies_without_dispatch() -> None:
    challenge = make_challenge(
        required_assurance=AssuranceLevel.LOW, initial_factor=F.TRANSACTIONAL_PASSWORD
    )
    ensure_can_verify(derive_state(challenge, [], NOW), F.TRANSACTIONAL_PASSWORD)


def test_verify_rejects_wrong_factor() -> None:
    state = derive_state(make_challenge(), attempts(SENT), NOW)
    with pytest.raises(ChallengeError) as exc:
        ensure_can_verify(state, F.OTP_SMS)
    assert _code(exc) == "CHALLENGE_WRONG_FACTOR"


def test_verify_rejects_closed_challenge() -> None:
    state = derive_state(make_challenge(), attempts(SENT, OK), NOW)
    with pytest.raises(ChallengeError) as exc:
        ensure_can_verify(state, F.OTP_WHATSAPP)
    assert _code(exc) == "CHALLENGE_CLOSED"


def test_unavailable_factor_needs_fallback() -> None:
    log = attempts((K.DISPATCH, F.OTP_WHATSAPP, R.DELIVERY_FAILED))
    state = derive_state(make_challenge(), log, NOW)
    with pytest.raises(ChallengeError) as exc:
        ensure_can_verify(state, F.OTP_WHATSAPP)
    assert _code(exc) == "CHALLENGE_FACTOR_UNAVAILABLE"
    with pytest.raises(ChallengeError) as exc:
        ensure_can_dispatch(make_challenge(), state)
    assert _code(exc) == "CHALLENGE_FACTOR_UNAVAILABLE"


def test_dispatch_allowed_for_pending_otp_and_resend() -> None:
    ensure_can_dispatch(make_challenge(), derive_state(make_challenge(), [], NOW))
    ensure_can_dispatch(make_challenge(), derive_state(make_challenge(), attempts(SENT), NOW))


def test_dispatch_rejects_closed_challenge() -> None:
    state = derive_state(make_challenge(), attempts(SENT, OK), NOW)
    with pytest.raises(ChallengeError) as exc:
        ensure_can_dispatch(make_challenge(), state)
    assert _code(exc) == "CHALLENGE_CLOSED"


def test_dispatch_rejects_non_dispatched_factor() -> None:
    challenge = make_challenge(initial_factor=F.FACE_BIOMETRICS)
    with pytest.raises(ChallengeError) as exc:
        ensure_can_dispatch(challenge, derive_state(challenge, [], NOW))
    assert _code(exc) == "CHALLENGE_NOT_DISPATCHABLE"


def test_dispatch_limit_caps_billable_resends() -> None:
    challenge = make_challenge()
    state = derive_state(challenge, attempts(SENT, SENT, SENT), NOW)
    assert state.dispatches_sent == 3
    with pytest.raises(ChallengeError) as exc:
        ensure_can_dispatch(challenge, state)
    assert _code(exc) == "CHALLENGE_DISPATCH_LIMIT"
