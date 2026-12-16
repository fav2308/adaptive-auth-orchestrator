"""Attack x factor matrix: which factors each attack defeats (rule fine-tuning, block 2).

Used to judge a step-up honestly: a fraud that was stepped up with a factor the attacker defeats
was not stopped. Binary on purpose (ADR-0025): a factor resists an attack or it does not. The
matrix is versioned; an unknown attack is assumed to defeat every factor (fail safe).
"""

from collections.abc import Mapping

from pydantic import BaseModel, field_validator

from orchestrator.domain.enums import FactorType
from orchestrator.domain.primitives import FROZEN, Identifier


class AttackMatrix(BaseModel):
    model_config = FROZEN

    version: Identifier
    #: attack scenario -> factors the attacker gets through
    defeated: Mapping[Identifier, frozenset[FactorType]]

    @field_validator("defeated")
    @classmethod
    def _no_passive(
        cls, value: Mapping[str, frozenset[FactorType]]
    ) -> Mapping[str, frozenset[FactorType]]:
        if any(FactorType.PASSIVE in factors for factors in value.values()):
            msg = "the passive factor is not a challenge: leave it out of the matrix"
            raise ValueError(msg)
        return value

    def resists(self, attack: str, factor: FactorType) -> bool:
        """Does ``factor`` stop ``attack``? Unknown attacks defeat everything."""
        defeated = self.defeated.get(attack)
        return defeated is not None and factor not in defeated


_KNOWLEDGE_AND_PHONE = frozenset(
    {FactorType.TRANSACTIONAL_PASSWORD, FactorType.OTP_SMS, FactorType.OTP_WHATSAPP}
)
_EVERYTHING = _KNOWLEDGE_AND_PHONE | {FactorType.FACE_BIOMETRICS}

#: Product-owner decisions (block 2):
#: - account takeover: the password is phished; OTP falls to the fake-call-center scam;
#: - SIM swap: the attacker receives SMS and re-registers WhatsApp on the new SIM;
#: - mule account: the owner cooperates, so every factor passes;
#: - credit abuse: no face-bureau check at onboarding yet, so the enrolled face is the
#:   fraudster's own and biometrics pass too.
ATTACK_MATRIX_V1 = AttackMatrix(
    version="attack-matrix-v1",
    defeated={
        "account_takeover": _KNOWLEDGE_AND_PHONE,
        "sim_swap": _KNOWLEDGE_AND_PHONE,
        "mule_account": _EVERYTHING,
        "credit_abuse": _EVERYTHING,
    },
)
