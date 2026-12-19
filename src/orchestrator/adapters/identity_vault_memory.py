"""Identity links in memory (local runs and unit tests)."""

from orchestrator.domain.identity import IdentityConflictError, IdentityLink, newest_first


class InMemoryIdentityVault:
    def __init__(self) -> None:
        self._links: dict[str, IdentityLink] = {}

    async def record(self, link: IdentityLink) -> bool:
        existing = self._links.get(str(link.event_id))
        if existing is not None:
            if existing.cpf_index != link.cpf_index:
                raise IdentityConflictError
            return False
        self._links[str(link.event_id)] = link
        return True

    async def by_index(self, cpf_index: str, limit: int = 50) -> tuple[IdentityLink, ...]:
        found = tuple(link for link in self._links.values() if link.cpf_index == cpf_index)
        return newest_first(found)[:limit]

    async def latest_for(self, consumer_id: str, subject_id: str) -> IdentityLink | None:
        found = tuple(
            link
            for link in self._links.values()
            if (link.consumer_id, link.subject_id) == (consumer_id, subject_id)
        )
        ordered = newest_first(found)
        return ordered[0] if ordered else None
