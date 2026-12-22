"""SYNTHETIC seed data: 5 demo customers and the onboarding identity pool (ADR-0052 §1, D).

Every name, CPF, phone and e-mail is made up. CPFs come from ``synthetic_cpf`` (seeds 5501
to 5505 for the customers, 5601 to 5620 for the pool), e-mails use ``exemplo.test`` and
phones the 555 prefix range. The passwords are public on purpose and documented in
``bank/README.md``: all five are ``2468``, the transactional password the orchestrator's
simulator accepts, so the ``transactional_password`` factor works in the demo (design Q-O4:
one 4-digit password for unlock and that factor).
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from bank_sim.domain.cpf import synthetic_cpf
from bank_sim.domain.models import Identity

#: The public SYNTHETIC password of the five demo customers.
DEMO_PASSWORD = "2468"  # noqa: S105 - documented synthetic demo value


class SeedCustomer(BaseModel):
    model_config = ConfigDict(frozen=True)

    customer_no: int
    handle: str
    name: str
    cpf: str
    phone: str
    email: str
    balance_brl: Decimal
    credit_limit_brl: Decimal


def _customer(n: int, handle: str, name: str, balance: str, limit: str) -> SeedCustomer:
    return SeedCustomer(
        customer_no=n,
        handle=handle,
        name=name,
        cpf=synthetic_cpf(5500 + n),
        phone=f"+55115550{n:05d}",
        email=f"{handle}@exemplo.test",
        balance_brl=Decimal(balance),
        credit_limit_brl=Decimal(limit),
    )


#: ``bank-cust-1`` to ``bank-cust-5``. Customer 5's account is 10 days old in the
#: orchestrator's bureau simulator (new-account Pix limit, ADR-0028).
SEED_CUSTOMERS: tuple[SeedCustomer, ...] = (
    _customer(1, "marina", "Marina Souza", "12500.00", "30000.00"),
    _customer(2, "joao", "João Ribeiro", "3200.50", "10000.00"),
    _customer(3, "ana", "Ana Carvalho", "48000.00", "30000.00"),
    _customer(4, "pedro", "Pedro Nunes", "750.00", "5000.00"),
    _customer(5, "lucia", "Lúcia Fernandes", "5000.00", "8000.00"),
)

_FIRST = (
    "Bruno",
    "Camila",
    "Diego",
    "Elisa",
    "Felipe",
    "Gabriela",
    "Heitor",
    "Isabela",
    "Igor",
    "Larissa",
)
_LAST = ("Andrade", "Barros")
_CITIES = ("São Paulo", "Rio de Janeiro", "Recife", "Porto Alegre", "Belo Horizonte")


def _identity(i: int) -> Identity:
    first, last = _FIRST[i % len(_FIRST)], _LAST[i // len(_FIRST)]
    handle = f"{first.lower()}.{last.lower()}"
    return Identity(
        identity_id=f"synth-{i + 1:02d}",
        customer_no=101 + i,
        name=f"{first} {last}",
        cpf=synthetic_cpf(5601 + i),
        phone=f"+55115551{i + 1:05d}",
        email=f"{handle}@exemplo.test",
        city=_CITIES[i % len(_CITIES)],
    )


#: 20 identities, ``bank-cust-101`` to ``bank-cust-120`` once opened (the orchestrator's
#: simulators know them as customers without an enrolled face until the bureau selfie).
IDENTITY_POOL: tuple[Identity, ...] = tuple(_identity(i) for i in range(20))

#: Every CPF the bank accepts; anything else is refused.
SYNTHETIC_CPFS: frozenset[str] = frozenset(
    {c.cpf for c in SEED_CUSTOMERS} | {i.cpf for i in IDENTITY_POOL}
)


def account_number(customer_no: int) -> str:
    """Agency 0001, a 6-digit account and a check digit (SYNTHETIC)."""
    base = f"{customer_no:06d}"
    check = sum(int(d) * (i + 2) for i, d in enumerate(reversed(base))) % 10
    return f"0001-{base}-{check}"
