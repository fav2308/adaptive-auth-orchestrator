"""Search for the analyst (ADR-0051, step C2): by the customer's CPF or by a case id.

- A **CPF** finds every decision of the customers linked to it (any consumer), newest
  first. Each CPF search is appended to the audit trail: who searched, when, the blind
  index and how much was found; never the CPF.
- A **case id** (a full event id, or at least its first 4 hex digits) finds that decision.
- Each hit says whether it is waiting in the review queue now.

No subject or device id leaves this service; the CPF only comes back masked.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel

from orchestrator.application.clock import Clock, utc_now
from orchestrator.application.identity import IdentityService
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.cpf import is_cpf, mask_cpf, parse_cpf
from orchestrator.domain.decision_search import DecisionRow, row
from orchestrator.domain.primitives import FROZEN
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.review_store import ReviewStore

DECISION = "decision"
#: Audit entry of a CPF search (LGPD accountability: who looked a customer up).
CUSTOMER_SEARCH = "customer_search"
#: Something shaped like a CPF (11 digits, maybe formatted): searched as one, valid or not.
_CPF_SHAPE = re.compile(r"^\d{3}\.?\d{3}\.?\d{3}-?\d{2}$")
#: A case id or its start: hex digits and dashes, at least 4 hex digits.
_CASE_ID = re.compile(r"^[0-9a-f-]{4,36}$")
#: How far back a case-id prefix is looked for among recent decisions.
_RECENT_SCAN = 1000
#: How many queued cases are checked to mark hits as pending.
_QUEUE_SCAN = 500


class SearchKind(StrEnum):
    CPF = "cpf"
    CASE = "case"
    #: Shaped like a CPF, but its check digits are wrong: nothing was searched.
    INVALID_CPF = "invalid_cpf"
    #: Neither a CPF nor a case id: nothing was searched.
    UNRECOGNIZED = "unrecognized"


class SearchHit(DecisionRow):
    #: Waiting for an analyst's verdict now.
    pending_review: bool


class SearchResult(BaseModel):
    model_config = FROZEN

    kind: SearchKind
    #: The CPF searched, masked (***.456.789-**); only for a CPF search.
    masked_cpf: str | None = None
    #: How many customers (consumer and subject) the CPF is linked to.
    customers: int = 0
    #: Newest first.
    hits: tuple[SearchHit, ...] = ()


def _latest_per_event(entries: Iterable[AuditEntry]) -> list[AuditEntry]:
    latest: dict[UUID, AuditEntry] = {}
    for entry in entries:
        kept = latest.get(entry.event_id)
        if kept is None or entry.sequence > kept.sequence:
            latest[entry.event_id] = entry
    return sorted(latest.values(), key=lambda e: e.sequence, reverse=True)


def _consumer(entry: AuditEntry) -> object:
    event = entry.payload.get("event")
    context = event.get("context") if isinstance(event, dict) else None
    return context.get("consumer_id") if isinstance(context, dict) else None


@dataclass(frozen=True)
class CustomerSearch:
    audit: AuditLog
    identity: IdentityService
    reviews: ReviewStore | None = None
    clock: Clock = utc_now

    async def search(self, operator_id: str, text: str, limit: int = 20) -> SearchResult:
        query = text.strip().lower()
        if _CPF_SHAPE.match(query):
            if not is_cpf(query):
                return SearchResult(kind=SearchKind.INVALID_CPF)
            return await self._by_cpf(operator_id, query, limit)
        if _CASE_ID.match(query) and sum(c != "-" for c in query) >= 4:
            return await self._by_case(query, limit)
        return SearchResult(kind=SearchKind.UNRECOGNIZED)

    async def _by_cpf(self, operator_id: str, cpf: str, limit: int) -> SearchResult:
        customers = await self.identity.customers(cpf)
        entries: list[AuditEntry] = []
        for customer in customers:
            found = await self.audit.for_subject(customer.subject_id, type=DECISION, limit=limit)
            entries.extend(e for e in found if _consumer(e) == customer.consumer_id)
        hits = await self._hits(_latest_per_event(entries)[:limit])
        await self.audit.append(
            audit_id=uuid4(),
            type=CUSTOMER_SEARCH,
            event_id=uuid4(),
            payload={
                "operator_id": operator_id,
                "cpf_index": self.identity.index_of(cpf),
                "customers": len(customers),
                "hits": len(hits),
            },
            timestamp=self.clock(),
        )
        return SearchResult(
            kind=SearchKind.CPF,
            masked_cpf=mask_cpf(parse_cpf(cpf)),
            customers=len(customers),
            hits=hits,
        )

    async def _by_case(self, query: str, limit: int) -> SearchResult:
        try:
            entries = [e for e in await self.audit.for_event(UUID(query)) if e.type == DECISION]
        except ValueError:  # a prefix: look among the recent decisions
            prefix = query.replace("-", "")
            recent = await self.audit.recent(limit=_RECENT_SCAN, type=DECISION)
            entries = [e for e in recent if e.event_id.hex.startswith(prefix)]
        hits = await self._hits(_latest_per_event(entries)[:limit])
        return SearchResult(kind=SearchKind.CASE, hits=hits)

    async def _hits(self, entries: list[AuditEntry]) -> tuple[SearchHit, ...]:
        pending: set[UUID] = set()
        if self.reviews is not None and entries:
            pending = {e.event_id for e in await self.reviews.pending(limit=_QUEUE_SCAN)}
        return tuple(
            SearchHit(**row(e).model_dump(), pending_review=e.event_id in pending) for e in entries
        )
