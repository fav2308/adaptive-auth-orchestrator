"""Operator API (``/ops``) for the dashboard: authenticated by an operator key with a role.

Thin: authentication and role checks here, everything else in application services (ADR-0038).
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel

from orchestrator.application.auth import OperatorAuthenticator
from orchestrator.domain.operator import Operator, OperatorRole, authorize

router = APIRouter(prefix="/ops", tags=["ops"])


def _authenticator(request: Request) -> OperatorAuthenticator:
    authenticator: OperatorAuthenticator = request.app.state.operator_authenticator
    return authenticator


async def authenticated_operator(
    authenticator: Annotated[OperatorAuthenticator, Depends(_authenticator)],
    authorization: Annotated[str | None, Header()] = None,
) -> Operator:
    """The operator behind ``Authorization: Bearer aaop_...``; 401 otherwise."""
    return await authenticator.operator_for(authorization)


AuthenticatedOperator = Annotated[Operator, Depends(authenticated_operator)]


def require_role(*roles: OperatorRole) -> Callable[[Operator], Awaitable[Operator]]:
    """Dependency: the authenticated operator if its role is one of ``roles``; 403 otherwise."""
    allowed = frozenset(roles)

    async def dependency(operator: AuthenticatedOperator) -> Operator:
        return authorize(operator, allowed)

    return dependency


class OperatorView(BaseModel):
    operator_id: str
    role: OperatorRole


@router.get("/me", response_model=OperatorView)
async def me(operator: AuthenticatedOperator) -> OperatorView:
    """Who the key belongs to and its role; the dashboard shows the screens of that role."""
    return OperatorView(operator_id=operator.operator_id, role=operator.role)
