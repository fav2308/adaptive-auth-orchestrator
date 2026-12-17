"""Divergence kind of a shadow policy's decision (ADR-0029)."""

import pytest

from orchestrator.domain.shadow import DivergenceKind, divergence_kind, payload_divergence

OTP = ("step_up", "substantial", "otp_whatsapp")


@pytest.mark.parametrize(
    ("shadow", "expected"),
    [
        (OTP, DivergenceKind.NONE),
        (("step_up", "high", "face_biometrics"), DivergenceKind.STRICTER),
        (("manual_review", None, None), DivergenceKind.STRICTER),
        (("deny", None, None), DivergenceKind.STRICTER),
        (("step_up", "low", "transactional_password"), DivergenceKind.MORE_PERMISSIVE),
        (("allow", None, None), DivergenceKind.MORE_PERMISSIVE),
        (("step_up", "substantial", "face_biometrics"), DivergenceKind.FACTOR),
        ((None, None, None), DivergenceKind.ERROR),
    ],
)
def test_kind_against_an_otp_step_up(
    shadow: tuple[str | None, str | None, str | None], expected: DivergenceKind
) -> None:
    assert divergence_kind(OTP, shadow) is expected


def test_review_is_laxer_than_deny_and_assurance_may_be_a_number() -> None:
    assert divergence_kind(("deny", 0, None), ("manual_review", None, None)) is (
        DivergenceKind.MORE_PERMISSIVE
    )
    assert divergence_kind(("step_up", 2, "otp_sms"), OTP) is DivergenceKind.FACTOR
    # An outcome without a level ignores a stray one.
    assert divergence_kind(("allow", 0, None), ("allow", "high", None)) is DivergenceKind.NONE


def test_payload_without_a_shadow_has_no_kind() -> None:
    assert payload_divergence({"decision": {"outcome": "allow"}}) is None
    assert payload_divergence({"decision": {"outcome": "allow"}, "shadow": None}) is None


def test_payload_with_a_failed_shadow_is_an_error() -> None:
    payload = {
        "decision": {"outcome": "allow", "required_assurance": 0, "selected_factor": None},
        "shadow": {"policy_version": "v", "error": "TimeoutError"},
    }
    assert payload_divergence(payload) is DivergenceKind.ERROR


def test_shadows_audited_before_adr_0029_ignore_the_factor() -> None:
    """They have no ``selected_factor``: only outcome and assurance are compared."""
    decision = {"outcome": "step_up", "required_assurance": 2, "selected_factor": "otp_sms"}
    legacy = {"policy_version": "v", "outcome": "step_up", "required_assurance": "substantial"}
    assert payload_divergence({"decision": decision, "shadow": legacy}) is DivergenceKind.NONE
    full = {**legacy, "selected_factor": None}
    assert payload_divergence({"decision": decision, "shadow": full}) is DivergenceKind.FACTOR
