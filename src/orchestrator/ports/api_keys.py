"""Port: lookup of API keys by their public id."""

from typing import Protocol

from orchestrator.domain.api_key import ApiKey


class ApiKeyStore(Protocol):
    async def find(self, key_id: str) -> ApiKey | None: ...
