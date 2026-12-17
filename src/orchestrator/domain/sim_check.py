"""SIM-change check before an OTP (rule fine-tuning, block 2, decision E; ADR-0026).

A SIM swap at the carrier hands the customer's number to the attacker, who then receives every
SMS and can re-register WhatsApp. So, when the factor chosen is an OTP, the orchestrator asks the
carrier when the SIM last changed. A recent change, or no answer at all (fail safe), rules OTP
out and the next eligible factor is chosen. Pure: the call itself lives in the application.
"""

from pydantic import BaseModel, Field

from orchestrator.domain.enums import FactorType
from orchestrator.domain.primitives import FROZEN

#: Factors delivered to the phone number: what a SIM swap defeats.
OTP_FACTORS: frozenset[FactorType] = frozenset({FactorType.OTP_SMS, FactorType.OTP_WHATSAPP})


class SimSignal(BaseModel):
    """What the carrier says about the number's SIM. ``None``: no change on record."""

    model_config = FROZEN

    days_since_change: int | None = Field(default=None, ge=0)


class SimCheckRule(BaseModel):
    """Part of a policy: check the SIM before an OTP; a change this recent rules OTP out."""

    model_config = FROZEN

    max_days: int = Field(ge=1, le=90)


def sim_check_exclusions(
    rule: SimCheckRule, signal: SimSignal | None
) -> tuple[frozenset[FactorType], str | None]:
    """Factors ruled out and the reason code. ``signal=None``: the check did not answer."""
    if signal is None:
        return OTP_FACTORS, "SIM_CHECK_UNAVAILABLE"
    days = signal.days_since_change
    if days is not None and days <= rule.max_days:
        return OTP_FACTORS, "SIM_CHANGED_RECENTLY"
    return frozenset(), None
