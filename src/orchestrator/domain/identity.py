"""Customer identity links (ADR-0051): the CPF a consumer sent with a decision, protected.

The link ties a decision's pseudonymous ``subject_id`` to a CPF that is stored only sealed
(AES-256-GCM) and found only through a blind index (HMAC-SHA256 under a separate key).
Append-only: a link is never updated or deleted.
"""

from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from orchestrator.domain.errors import DomainError
from orchestrator.domain.primitives import Identifier


class IdentityLink(BaseModel):
    model_config = ConfigDict(frozen=True)

    #: The decision that carried the CPF; one link per decision.
    event_id: UUID
    consumer_id: Identifier
    subject_id: Identifier
    #: HMAC-SHA256 of the CPF digits, hex: equal CPFs, equal index; no way back.
    cpf_index: str = Field(pattern=r"^[0-9a-f]{64}$")
    #: Which encryption key sealed it (key rotation).
    key_id: Identifier
    #: Nonce and AES-GCM ciphertext; the consumer and subject are its associated data.
    cpf_sealed: bytes
    recorded_at: AwareDatetime


class IdentityConflictError(DomainError):
    """The decision already carried another CPF: nothing was written."""

    code = "CUSTOMER_DOCUMENT_CONFLICT"

    def __init__(self) -> None:
        super().__init__("this event_id was already sent with another customer_document")


def newest_first(links: tuple[IdentityLink, ...]) -> tuple[IdentityLink, ...]:
    return tuple(
        sorted(links, key=lambda link: (link.recorded_at, str(link.event_id)), reverse=True)
    )
