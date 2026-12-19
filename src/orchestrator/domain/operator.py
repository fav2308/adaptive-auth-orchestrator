"""Operator keys: people who work the platform, not consumers that call it (ADR-0038).

An operator is a fraud analyst or a FinOps person using the dashboard. Its key has its own
format, ``aaop_<key_id>_<secret>``, so a consumer key never opens ``/ops`` and an operator key
never decides. Only ``sha256(key)`` is stored, as for consumer keys (ADR-0009). The role says
what the key may do; the operator id is who is recorded as having done it.
"""

import hmac
import re
import secrets
from datetime import datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, Field

from orchestrator.domain.api_key import AuthenticationError, hash_key
from orchestrator.domain.errors import DomainError
from orchestrator.domain.primitives import FROZEN, Identifier

_KEY_RE = re.compile(r"^aaop_([a-z0-9]{8,16})_([A-Za-z0-9-]{32,128})$")


class OperatorRole(StrEnum):
    #: Works the manual review queue: reads cases, asks for an opinion, records verdicts.
    ANALYST = "analyst"
    #: Reads spend of every cost center: showback, budgets, LLM cost.
    FINOPS = "finops"


class ForbiddenError(DomainError):
    """A valid operator whose role does not allow this."""

    code = "FORBIDDEN"


class Operator(BaseModel):
    model_config = FROZEN

    operator_id: Identifier
    role: OperatorRole


class OperatorKey(BaseModel):
    model_config = FROZEN

    key_id: str = Field(pattern=r"^[a-z0-9]{8,16}$")
    operator_id: Identifier
    role: OperatorRole
    key_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: AwareDatetime
    approved_by: Identifier
    revoked_at: AwareDatetime | None = None

    def is_active(self, now: datetime) -> bool:
        return self.revoked_at is None or now < self.revoked_at


def operator_key_id_of(plaintext: str) -> str | None:
    """The public id of a well-formed operator key, or ``None``."""
    match = _KEY_RE.match(plaintext)
    return match.group(1) if match else None


def new_operator_key(
    operator_id: str,
    role: OperatorRole,
    approved_by: str,
    now: datetime,
    *,
    key_id: str | None = None,
) -> tuple[str, OperatorKey]:
    """Generate a key. Returns ``(plaintext, record)``; store the record, show the plaintext."""
    kid = key_id or secrets.token_hex(5)
    plaintext = f"aaop_{kid}_{secrets.token_hex(24)}"
    record = OperatorKey(
        key_id=kid,
        operator_id=operator_id,
        role=role,
        key_hash=hash_key(plaintext),
        created_at=now,
        approved_by=approved_by,
    )
    return plaintext, record


def authenticate_operator(plaintext: str, record: OperatorKey | None, now: datetime) -> Operator:
    """The operator of a valid key, or :class:`AuthenticationError`."""
    valid = (
        record is not None
        and hmac.compare_digest(record.key_hash, hash_key(plaintext))
        and record.is_active(now)
    )
    if not valid or record is None:
        raise AuthenticationError("invalid or missing operator key")
    return Operator(operator_id=record.operator_id, role=record.role)


def authorize(operator: Operator, allowed: frozenset[OperatorRole]) -> Operator:
    """``operator`` if its role is allowed; :class:`ForbiddenError` otherwise."""
    if operator.role not in allowed:
        msg = f"role {operator.role.value!r} may not do this"
        raise ForbiddenError(msg)
    return operator
