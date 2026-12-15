"""Policy lifecycle stored in Postgres (append-only), served from memory.

Decisions never read the database: a snapshot of the active (and shadow) policy is refreshed
in the background, so an activation or a rollback takes effect within one refresh interval.
"""

import asyncio
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from orchestrator.domain.policy import Policy
from orchestrator.domain.policy_lifecycle import (
    PolicySet,
    PolicyStatus,
    PolicyTransition,
    check_registration,
    content_hash,
    derive_statuses,
    plan_transition,
    policy_set,
    registration,
)
from orchestrator.infra.db import policy_transition, policy_version

logger = logging.getLogger(__name__)

#: Serializes lifecycle changes ("POLI") so there is never more than one active policy.
POLICY_LIFECYCLE_LOCK_KEY = 0x504F4C49


def _transition_from_row(row: Any) -> PolicyTransition:
    return PolicyTransition(
        version=row.version,
        from_status=PolicyStatus(row.from_status) if row.from_status else None,
        to_status=PolicyStatus(row.to_status),
        approved_by=row.approved_by,
        changed_at=row.changed_at,
    )


async def _transitions(conn: AsyncConnection) -> list[PolicyTransition]:
    rows = await conn.execute(select(policy_transition).order_by(policy_transition.c.seq))
    return [_transition_from_row(r) for r in rows]


async def _policies(conn: AsyncConnection) -> dict[str, Policy]:
    rows = await conn.execute(select(policy_version.c.version, policy_version.c.document))
    return {r.version: Policy.model_validate(r.document) for r in rows}


async def _append(conn: AsyncConnection, changes: tuple[PolicyTransition, ...]) -> None:
    await conn.execute(
        insert(policy_transition),
        [
            {
                "version": t.version,
                "from_status": t.from_status.value if t.from_status else None,
                "to_status": t.to_status.value,
                "approved_by": t.approved_by,
                "changed_at": t.changed_at,
            }
            for t in changes
        ],
    )


async def _lock(conn: AsyncConnection) -> None:
    await conn.execute(
        text("SELECT pg_advisory_xact_lock(:key)"), {"key": POLICY_LIFECYCLE_LOCK_KEY}
    )


class PostgresPolicyRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def register(self, policy: Policy, approved_by: str, at: datetime) -> bool:
        """Register a new version as draft; ``False`` if already registered identically."""
        async with self._engine.begin() as conn:
            await _lock(conn)
            existing = (await _policies(conn)).get(policy.version)
            if not check_registration(existing, policy):
                return False
            await conn.execute(
                insert(policy_version).values(
                    version=policy.version,
                    document=policy.model_dump(mode="json"),
                    content_sha256=content_hash(policy),
                    registered_by=approved_by,
                    registered_at=at,
                )
            )
            await _append(conn, (registration(policy, approved_by, at),))
            return True

    async def transition(
        self, version: str, target: PolicyStatus, approved_by: str, at: datetime
    ) -> tuple[PolicyTransition, ...]:
        async with self._engine.begin() as conn:
            await _lock(conn)
            statuses = derive_statuses(await _transitions(conn))
            changes = plan_transition(statuses, version, target, approved_by, at)
            await _append(conn, changes)
            return changes

    async def overview(self) -> list[tuple[Policy, PolicyStatus]]:
        async with self._engine.connect() as conn:
            policies = await _policies(conn)
            statuses = derive_statuses(await _transitions(conn))
        return [(policies[v], statuses[v]) for v in sorted(policies)]

    async def history(self) -> list[PolicyTransition]:
        async with self._engine.connect() as conn:
            return await _transitions(conn)

    async def policy_set(self) -> PolicySet | None:
        async with self._engine.connect() as conn:
            return policy_set(await _policies(conn), derive_statuses(await _transitions(conn)))


class PostgresPolicyRegistry:
    def __init__(self, repository: PostgresPolicyRepository) -> None:
        self._repository = repository
        self._set: PolicySet | None = None

    async def refresh(self) -> int:
        """Reload the policy set; returns 1 when a policy is active, else 0."""
        loaded = await self._repository.policy_set()
        if loaded is not None:
            self._set = loaded
        return 0 if self._set is None else 1

    def current(self) -> PolicySet:
        if self._set is None:
            msg = "no active policy loaded"
            raise RuntimeError(msg)
        return self._set

    async def refresh_forever(self, interval_seconds: float) -> None:
        """Background loop; a failed refresh keeps serving the last good snapshot."""
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await self.refresh()
            except Exception:
                logger.exception("policy registry refresh failed; serving the last snapshot")
