"""Identity links against real Postgres (migration 0019, ADR-0051). SYNTHETIC CPFs only."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.identity_vault_postgres import PostgresIdentityVault
from orchestrator.application.identity import CpfProtector, IdentityService, PiiKeys
from orchestrator.domain.cpf import synthetic_cpf
from orchestrator.domain.identity import IdentityConflictError
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration

CPF = synthetic_cpf(11)


async def test_link_search_mask_and_conflict(engine: AsyncEngine) -> None:
    vault = PostgresIdentityVault(engine)
    service = IdentityService(vault, CpfProtector(PiiKeys.local()), clock=lambda: FIXED_NOW)
    event = uuid4()
    assert await service.link(event, "pix-app", "subj-1", CPF)
    assert not await service.link(event, "pix-app", "subj-1", CPF)
    with pytest.raises(IdentityConflictError):
        await service.link(event, "pix-app", "subj-1", synthetic_cpf(12))
    await service.link(uuid4(), "cards-app", "subj-7", CPF)

    found = await service.customers(CPF)
    assert {(c.consumer_id, c.subject_id) for c in found} == {
        ("pix-app", "subj-1"),
        ("cards-app", "subj-7"),
    }
    assert await service.masked_cpf("pix-app", "subj-1") == f"***.{CPF[3:6]}.{CPF[6:9]}-**"
    assert await vault.latest_for("pix-app", "nobody") is None

    async with engine.connect() as conn:
        stored = (await conn.execute(text("SELECT cpf_sealed FROM customer_identity"))).scalars()
        assert all(CPF.encode() not in bytes(value) for value in stored)


async def test_links_are_append_only(engine: AsyncEngine) -> None:
    service = IdentityService(
        PostgresIdentityVault(engine), CpfProtector(PiiKeys.local()), clock=lambda: FIXED_NOW
    )
    await service.link(uuid4(), "pix-app", "subj-1", CPF)
    for statement in (
        "UPDATE customer_identity SET subject_id = 'x'",
        "DELETE FROM customer_identity",
        "TRUNCATE customer_identity",
    ):
        with pytest.raises(DBAPIError):
            async with engine.begin() as conn:
                await conn.execute(text(statement))
