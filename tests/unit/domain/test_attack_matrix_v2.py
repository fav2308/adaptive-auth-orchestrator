"""Attack matrix v2 (ADR-0031): a bureau-checked face resists credit abuse."""

import pytest
from pydantic import ValidationError

from orchestrator.domain.attack_matrix import (
    ATTACK_MATRICES,
    ATTACK_MATRIX_V1,
    ATTACK_MATRIX_V2,
    AttackMatrix,
)
from orchestrator.domain.enums import FactorType

FACE, OTP, PASSWORD = (
    FactorType.FACE_BIOMETRICS,
    FactorType.OTP_WHATSAPP,
    FactorType.TRANSACTIONAL_PASSWORD,
)


def test_face_resists_credit_abuse_only_when_the_enrollment_was_checked() -> None:
    assert ATTACK_MATRIX_V2.resists("credit_abuse", FACE, bureau_checked=True)
    assert not ATTACK_MATRIX_V2.resists("credit_abuse", FACE)
    assert not ATTACK_MATRIX_V2.resists("credit_abuse", OTP, bureau_checked=True)
    assert not ATTACK_MATRIX_V2.resists("credit_abuse", PASSWORD, bureau_checked=True)
    # The mule's own face is really theirs; takeover and SIM swap are unchanged.
    assert not ATTACK_MATRIX_V2.resists("mule_account", FACE, bureau_checked=True)
    assert ATTACK_MATRIX_V2.resists("account_takeover", FACE, bureau_checked=True)
    assert not ATTACK_MATRIX_V2.resists("sim_swap", OTP, bureau_checked=True)
    # Unknown attacks still defeat everything; v1 ignores the provenance.
    assert not ATTACK_MATRIX_V2.resists("new_scam", FACE, bureau_checked=True)
    assert not ATTACK_MATRIX_V1.resists("credit_abuse", FACE, bureau_checked=True)
    assert set(ATTACK_MATRICES) == {"attack-matrix-v1", "attack-matrix-v2"}


@pytest.mark.parametrize(
    "checked",
    [
        {"credit_abuse": frozenset({FactorType.OTP_SMS})},  # not defeated without the check
        {"unknown": frozenset()},  # attack not in the matrix
        {"credit_abuse": frozenset({FactorType.PASSIVE})},
    ],
)
def test_a_check_can_only_remove_defeated_factors(
    checked: dict[str, frozenset[FactorType]],
) -> None:
    with pytest.raises(ValidationError):
        AttackMatrix(
            version="m",
            defeated={"credit_abuse": frozenset({PASSWORD})},
            defeated_if_bureau_checked=checked,
        )
