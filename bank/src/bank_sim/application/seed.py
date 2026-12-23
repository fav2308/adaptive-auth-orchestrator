"""Seed the 5 SYNTHETIC customers (no-op for those already there)."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid5

from bank_sim.domain.models import Customer, LedgerEntry, LedgerKind
from bank_sim.domain.synthetic import DEMO_PASSWORD, SEED_CUSTOMERS, account_number

#: Fixed SYNTHETIC creation time of the seeded accounts.
SEEDED_AT = datetime(2025, 6, 1, 12, 0, tzinfo=UTC)
_SEED_NAMESPACE = UUID("6f726c61-7365-6564-8000-000000000005")


def seed_rows(hash_password: Callable[[str], str]) -> list[tuple[Customer, LedgerEntry]]:
    """Each seeded customer with its opening credit; the password hashed now (argon2id)."""
    rows = []
    for seed in SEED_CUSTOMERS:
        customer = Customer(
            customer_no=seed.customer_no,
            handle=seed.handle,
            name=seed.name,
            cpf=seed.cpf,
            phone=seed.phone,
            email=seed.email,
            account_number=account_number(seed.customer_no),
            password_hash=hash_password(DEMO_PASSWORD),
            credit_limit_brl=seed.credit_limit_brl,
            identity_id=None,
            created_at=SEEDED_AT,
        )
        opening = LedgerEntry(
            entry_id=uuid5(_SEED_NAMESPACE, f"opening-{seed.customer_no}"),
            customer_no=seed.customer_no,
            kind=LedgerKind.OPENING_CREDIT,
            amount_brl=seed.balance_brl,
            created_at=SEEDED_AT,
        )
        rows.append((customer, opening))
    return rows
