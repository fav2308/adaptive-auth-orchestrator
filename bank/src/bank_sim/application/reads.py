"""Reads: the customer's account, the security center (design SEC-10/15/20) and the demo.

Customer-safe projections only: no reason code, no score, no coordinate, no app signal.
"""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from bank_sim.application.core import Authenticated, BankContext
from bank_sim.application.money import pix_limits
from bank_sim.application.outcomes import OperationOut, operation_out
from bank_sim.domain.app_signals import DemoScenario
from bank_sim.domain.cpf import mask_cpf
from bank_sim.domain.money import Money
from bank_sim.domain.pix import PixLimits
from bank_sim.domain.synthetic import DEMO_PASSWORD, SEED_CUSTOMERS

RECENT_LOGINS_DAYS = 30


class Me(BaseModel):
    handle: str
    name: str
    first_name: str
    masked_cpf: str
    account_number: str
    balance_brl: Money
    password_set: bool


async def me(ctx: BankContext, auth: Authenticated) -> Me:
    c = auth.customer
    return Me(
        handle=c.handle,
        name=c.name,
        first_name=c.first_name,
        masked_cpf=mask_cpf(c.cpf),
        account_number=c.account_number,
        balance_brl=await ctx.store.balance(c.customer_no),
        password_set=c.password_hash is not None,
    )


class StatementLine(BaseModel):
    kind: str
    amount_brl: Money
    created_at: datetime
    operation_id: UUID | None


class Statement(BaseModel):
    balance_brl: Money
    lines: list[StatementLine]
    operations: list[OperationOut]


async def statement(ctx: BankContext, auth: Authenticated, limit: int = 50) -> Statement:
    n = auth.customer.customer_no
    return Statement(
        balance_brl=await ctx.store.balance(n),
        lines=[
            StatementLine(
                kind=e.kind.value,
                amount_brl=e.amount_brl,
                created_at=e.created_at,
                operation_id=e.operation_id,
            )
            for e in await ctx.store.ledger(n, limit)
        ],
        operations=[operation_out(o) for o in await ctx.store.operations(n, limit)],
    )


class Device(BaseModel):
    binding_id: UUID
    bound_at: datetime
    last_seen_at: datetime
    this_device: bool
    unbound_at: datetime | None = None


class Devices(BaseModel):
    """Trusted installs (at most 2, ADR-0052 q3) and previous ones. No model name or OS is
    kept: the app labels "this phone" itself (app signals are never stored)."""

    max_trusted: int
    trusted: list[Device]
    previous: list[Device]


async def devices(ctx: BankContext, auth: Authenticated) -> Devices:
    trusted: list[Device] = []
    previous: list[Device] = []
    for b in await ctx.store.bindings(auth.customer.customer_no):
        device = Device(
            binding_id=b.binding_id,
            bound_at=b.bound_at,
            last_seen_at=b.last_seen_at,
            this_device=b.binding_id == auth.session.binding_id,
            unbound_at=b.unbound_at,
        )
        (trusted if b.unbound_at is None else previous).append(device)
    return Devices(max_trusted=ctx.settings.max_bound_installs, trusted=trusted, previous=previous)


class LoginLine(BaseModel):
    occurred_at: datetime
    #: ``ok`` (Entrada), ``confirmed`` (confirmed with a factor) or ``blocked``.
    result: str
    #: The factor family when confirmed: ``password``, ``code`` or ``face``.
    factor_family: str | None
    #: A Brazilian state, derived by the bank from the geohash (never a coordinate).
    region: str | None
    this_device: bool


def _family(factor: str | None) -> str | None:
    if factor is None:
        return None
    if factor.startswith("otp"):
        return "code"
    if factor.startswith("face"):
        return "face"
    return "password"


async def recent_logins(ctx: BankContext, auth: Authenticated) -> list[LoginLine]:
    since = ctx.clock() - timedelta(days=RECENT_LOGINS_DAYS)
    return [
        LoginLine(
            occurred_at=r.occurred_at,
            result=r.result.value,
            factor_family=_family(r.factor),
            region=r.region,
            this_device=r.binding_id == auth.session.binding_id,
        )
        for r in await ctx.store.login_records(auth.customer.customer_no, since)
    ]


def limits(ctx: BankContext) -> PixLimits:
    return pix_limits(ctx)


# --- Demo --------------------------------------------------------------------------------


class DemoCustomer(BaseModel):
    handle: str
    name: str
    password: str


class DemoStatus(BaseModel):
    """Demo mode only (``BANK_DEMO=true``): what the panel needs. Every value is public and
    SYNTHETIC."""

    demo: bool
    scenarios: list[str]
    #: Whether the orchestrator accepts scenario events and applies their directives
    #: (``BANK_DEMO_DIRECTIVES``, declared to match the orchestrator's ``AAO_DEMO_SCENARIOS``).
    directives: bool
    #: Whether the orchestrator applies directives is its own setting
    #: (``AAO_DEMO_SCENARIOS``); with it off, a scenario event is refused (ADR-0052, 5.2b).
    directives_note: str
    otp_code: str
    customers: list[DemoCustomer]
    face_captures: dict[str, str]


def demo_status(ctx: BankContext) -> DemoStatus:
    return DemoStatus(
        demo=True,
        scenarios=[s.value for s in DemoScenario],
        directives=ctx.settings.demo_directives,
        directives_note=(
            "travel and sim_swap steer the orchestrator's simulators when it runs with "
            "AAO_DEMO_SCENARIOS=true; the other scenarios change only what the app sends"
        ),
        otp_code=ctx.settings.demo_otp_code,
        customers=[
            DemoCustomer(handle=c.handle, name=c.name, password=DEMO_PASSWORD)
            for c in SEED_CUSTOMERS
        ],
        face_captures={
            "capture-demo-ok": "face 1:1 passes",
            "capture-demo-spoof": "face 1:1 fails",
            "capture-demo-bureau-ok": "bureau selfie matches",
            "capture-demo-bureau-mismatch": "bureau selfie does not match",
        },
    )


class DemoEvent(BaseModel):
    event_id: UUID
    occurred_at: datetime
    use_case: str
    outcome: str
    amount_brl: Money | None
    why_category: str | None
    review_deadline: datetime | None
    scenario: str | None


async def demo_events(ctx: BankContext, auth: Authenticated, limit: int = 20) -> list[DemoEvent]:
    return [
        DemoEvent(
            event_id=e.event_id,
            occurred_at=e.occurred_at,
            use_case=e.use_case,
            outcome=e.outcome,
            amount_brl=e.amount_brl,
            why_category=e.why_category.value if e.why_category else None,
            review_deadline=e.review_deadline,
            scenario=e.scenario,
        )
        for e in await ctx.store.event_log(auth.customer.customer_no, limit)
    ]


def as_json(models: list[Any]) -> list[dict[str, Any]]:
    return [m.model_dump(mode="json") for m in models]
