"""Authentication dependency: the API key decides the consumer (no business logic here)."""

from typing import Annotated

from fastapi import Depends, Header, Request

from orchestrator.application.auth import Authenticator
from orchestrator.domain.consumer import ConsumerRejection
from orchestrator.domain.errors import ConsumerRejectedError


def _authenticator(request: Request) -> Authenticator:
    authenticator: Authenticator = request.app.state.authenticator
    return authenticator


async def authenticated_consumer(
    authenticator: Annotated[Authenticator, Depends(_authenticator)],
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """``consumer_id`` of the caller, from ``Authorization: Bearer aao_...``."""
    return await authenticator.consumer_for(authorization)


AuthenticatedConsumer = Annotated[str, Depends(authenticated_consumer)]


def resolve_consumer(authenticated: str, declared: str | None) -> str:
    """The credential wins; a different declared ``consumer_id`` is refused (403)."""
    if declared is not None and declared != authenticated:
        raise ConsumerRejectedError(
            ConsumerRejection.CONSUMER_MISMATCH,
            "consumer_id does not match the API key",
        )
    return authenticated
