"""Attack x factor matrix (ADR-0025)."""

import pytest
from pydantic import ValidationError

from orchestrator.adapters.lake_generator import ATTACK_MIX
from orchestrator.domain.attack_matrix import ATTACK_MATRIX_V1, AttackMatrix
from orchestrator.domain.enums import FactorType

PASSWORD = FactorType.TRANSACTIONAL_PASSWORD
SMS, WHATSAPP, FACE = FactorType.OTP_SMS, FactorType.OTP_WHATSAPP, FactorType.FACE_BIOMETRICS


def test_v1_covers_every_simulated_attack() -> None:
    assert {name for name, _ in ATTACK_MIX} == set(ATTACK_MATRIX_V1.defeated)


@pytest.mark.parametrize(
    ("attack", "resisting"),
    [
        # OTP falls to the fake-call-center scam (product decision).
        ("account_takeover", {FACE}),
        ("sim_swap", {FACE}),
        # The owner cooperates.
        ("mule_account", set()),
        # No face-bureau check at onboarding yet: the enrolled face is the fraudster's.
        ("credit_abuse", set()),
    ],
)
def test_v1_product_decisions(attack: str, resisting: set[FactorType]) -> None:
    challenges = {PASSWORD, SMS, WHATSAPP, FACE}
    assert {f for f in challenges if ATTACK_MATRIX_V1.resists(attack, f)} == resisting


def test_an_unknown_attack_defeats_every_factor() -> None:
    assert not ATTACK_MATRIX_V1.resists("new_scam", FACE)


def test_the_passive_factor_is_not_a_challenge() -> None:
    with pytest.raises(ValidationError, match="passive"):
        AttackMatrix(version="m", defeated={"x": frozenset({FactorType.PASSIVE})})
