"""Personal-loan simulation (design CRD-02/03). Pure, SYNTHETIC rates.

Underwriting is outside the orchestrator: every offer is pre-approved up to the customer's
SYNTHETIC limit (design Q-C2). The orchestrator decides only the authentication of the
request (``credit_request``). There are no fees and no IOF in this simulation, so the CET
equals the interest rate; the app says so.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel

from bank_sim.domain.money import CENTS, Money

INSTALLMENT_CHOICES: tuple[int, ...] = (6, 12, 18, 24)
MIN_AMOUNT = Decimal("500.00")
FIRST_DUE_DAYS = 30


class CreditOutOfRangeError(ValueError):
    """Amount or installments outside the offer."""


class Simulation(BaseModel):
    amount_brl: Money
    installments: int
    installment_brl: Money
    total_brl: Money
    monthly_rate_pct: Money
    yearly_rate_pct: Money
    cet_monthly_pct: Money
    cet_yearly_pct: Money
    iof_brl: Money
    first_due_date: date


def simulate(
    amount: Decimal, installments: int, *, monthly_rate: Decimal, limit: Decimal, today: date
) -> Simulation:
    """Price-table installments (French system). Raises ``CreditOutOfRangeError``."""
    if installments not in INSTALLMENT_CHOICES:
        msg = f"installments must be one of {INSTALLMENT_CHOICES}"
        raise CreditOutOfRangeError(msg)
    if amount < MIN_AMOUNT or amount > limit:
        msg = "amount is outside the offer"
        raise CreditOutOfRangeError(msg)
    i = monthly_rate
    factor = (1 + i) ** installments
    installment = (amount * i * factor / (factor - 1)).quantize(CENTS, ROUND_HALF_UP)
    yearly = ((1 + i) ** 12 - 1) * 100
    monthly = i * 100
    return Simulation(
        amount_brl=amount,
        installments=installments,
        installment_brl=installment,
        total_brl=installment * installments,
        monthly_rate_pct=monthly.quantize(CENTS, ROUND_HALF_UP),
        yearly_rate_pct=yearly.quantize(CENTS, ROUND_HALF_UP),
        cet_monthly_pct=monthly.quantize(CENTS, ROUND_HALF_UP),
        cet_yearly_pct=yearly.quantize(CENTS, ROUND_HALF_UP),
        iof_brl=Decimal("0.00"),
        first_due_date=today + timedelta(days=FIRST_DUE_DAYS),
    )
