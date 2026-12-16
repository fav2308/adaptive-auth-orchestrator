"""Authenticate the caller from its API key (``Authorization: Bearer aao_...``)."""

from dataclasses import dataclass

from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.api_key import AuthenticationError, authenticate, key_id_of
from orchestrator.ports.api_keys import ApiKeyStore


@dataclass
class Authenticator:
    keys: ApiKeyStore
    clock: Clock = utc_now

    async def consumer_for(self, authorization: str | None) -> str:
        """The authenticated ``consumer_id``; raises ``AuthenticationError`` otherwise."""
        scheme, _, token = (authorization or "").partition(" ")
        key_id = key_id_of(token.strip()) if scheme.lower() == "bearer" else None
        if key_id is None:
            raise AuthenticationError("invalid or missing API key")
        return authenticate(token.strip(), await self.keys.find(key_id), self.clock())
