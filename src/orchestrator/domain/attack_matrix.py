"""Attack x factor matrix: which factors each attack defeats (rule fine-tuning, block 2).

Used to judge a step-up honestly: a fraud that was stepped up with a factor the attacker defeats
was not stopped. Binary on purpose (ADR-0025): a factor resists an attack or it does not. The
matrix is versioned; an unknown attack is assumed to defeat every factor (fail safe).
"""

from collections.abc import Mapping

from pydantic import BaseModel, Field, field_validator, model_validator

from orchestrator.domain.enums import FactorType
from orchestrator.domain.primitives import FROZEN, Identifier


class AttackMatrix(BaseModel):
    model_config = FROZEN

    version: Identifier
    #: attack scenario -> factors the attacker gets through
    defeated: Mapping[Identifier, frozenset[FactorType]]
    #: v2 (ADR-0031): what the attacker still gets through when the subject's face was
    #: checked against the face bureau at onboarding. Attacks not listed: as in ``defeated``.
    defeated_if_bureau_checked: Mapping[Identifier, frozenset[FactorType]] = Field(
        default_factory=dict
    )

    @field_validator("defeated", "defeated_if_bureau_checked")
    @classmethod
    def _no_passive(
        cls, value: Mapping[str, frozenset[FactorType]]
    ) -> Mapping[str, frozenset[FactorType]]:
        if any(FactorType.PASSIVE in factors for factors in value.values()):
            msg = "the passive factor is not a challenge: leave it out of the matrix"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _a_check_only_helps(self) -> "AttackMatrix":
        for attack, factors in self.defeated_if_bureau_checked.items():
            if attack not in self.defeated or not factors <= self.defeated[attack]:
                msg = f"{attack}: a bureau-checked face can only remove defeated factors"
                raise ValueError(msg)
        return self

    def resists(self, attack: str, factor: FactorType, *, bureau_checked: bool = False) -> bool:
        """Does ``factor`` stop ``attack``? Unknown attacks defeat everything.

        ``bureau_checked``: the subject's enrolled face was checked against the face bureau
        at onboarding (ADR-0031).
        """
        defeated = self.defeated.get(attack)
        if bureau_checked and attack in self.defeated_if_bureau_checked:
            defeated = self.defeated_if_bureau_checked[attack]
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

#: Product-owner decision B (ADR-0031): a face checked against the bureau at onboarding (1:1
#: with the document photo, 1:N search) is not the farm's own face, so it resists credit abuse.
#: A mule account still defeats it: its owner cooperates and the face is really theirs.
ATTACK_MATRIX_V2 = AttackMatrix(
    version="attack-matrix-v2",
    defeated=ATTACK_MATRIX_V1.defeated,
    defeated_if_bureau_checked={"credit_abuse": _KNOWLEDGE_AND_PHONE},
)
#: ADR-0032 (decision D-i): the bureau selfie of a customer without a face joins the matrix.
#: It is checked against the document photo and the bureau's faces under other identities, so
#: it resists what face 1:1 resists and the farm too; a mule account still defeats it, since
#: its owner cooperates (v1: "every factor passes"). Otherwise as v2.
ATTACK_MATRIX_V3 = AttackMatrix(
    version="attack-matrix-v3",
    defeated={
        **ATTACK_MATRIX_V2.defeated,
        "mule_account": _EVERYTHING | {FactorType.FACE_BUREAU},
    },
    defeated_if_bureau_checked=ATTACK_MATRIX_V2.defeated_if_bureau_checked,
)
ATTACK_MATRICES: dict[str, AttackMatrix] = {
    m.version: m for m in (ATTACK_MATRIX_V1, ATTACK_MATRIX_V2, ATTACK_MATRIX_V3)
}
