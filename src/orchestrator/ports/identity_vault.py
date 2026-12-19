"""Port: append-only store of customer identity links (ADR-0051)."""

from typing import Protocol

from orchestrator.domain.identity import IdentityLink


class IdentityVault(Protocol):
    async def record(self, link: IdentityLink) -> bool:
        """Append the link; ``False`` if the event already has this same CPF (a retry).

        Raises ``IdentityConflictError`` if the event already has another CPF.
        """
        ...

    async def by_index(self, cpf_index: str, limit: int = 50) -> tuple[IdentityLink, ...]:
        """Links of one CPF, newest first, at most ``limit``."""
        ...

    async def latest_for(self, consumer_id: str, subject_id: str) -> IdentityLink | None:
        """The newest link of a consumer's subject, if any."""
        ...
