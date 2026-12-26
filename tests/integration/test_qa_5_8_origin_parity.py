"""QA of step 5.8: ``origin`` on Postgres equals the in-memory reference (ADR-0045, ADR-0052).

Combined with the other filters and walked page by page with ``before``, over markers a real
store may hold (well formed, odd, or not a dict). SYNTHETIC payloads only.
"""

import itertools
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.postgres_store import PostgresAuditLog
from orchestrator.domain.decision_search import DecisionQuery

pytestmark = pytest.mark.integration

MARKERS: list[object] = [
    {"schema_version": "app-signals-v1", "source": "device", "scenario": None},
    {"schema_version": "app-signals-v1", "source": "scenario", "scenario": "new_wifi"},
    {"schema_version": "app-signals-v1", "source": "scenario", "scenario": None},
    # 5.8b markers carry ``sections``; the origin filter must read them the same way.
    {
        "schema_version": "app-signals-v1",
        "source": "device",
        "scenario": None,
        "sections": {"device": "present", "location": None, "location_permission": None},
    },
    {
        "schema_version": "app-signals-v1",
        "source": "scenario",
        "scenario": "travel",
        "sections": {"location": "present", "location_permission": "denied"},
    },
    None,  # no app signals at all
    {"source": None},
    {"source": 1},
    {"source": "DEVICE"},
    {"source": ["device"]},
    {},
    [],
    "scenario",
]


async def test_origin_with_other_filters_and_pages_matches_memory(engine: AsyncEngine) -> None:
    postgres, memory = PostgresAuditLog(engine), InMemoryAuditLog()
    start = datetime.now(UTC) - timedelta(hours=1)
    for n, (marker, use_case, outcome) in enumerate(
        itertools.product(MARKERS, ("login", "pix"), ("allow", "deny"))
    ):
        payload: dict[str, Any] = {
            "event": {"context": {"use_case": use_case, "consumer_id": "bank-app"}},
            "assessment": {"score": n % 100},
            "decision": {"outcome": outcome, "reason_codes": ["DEVICE_NEW"] if n % 2 else []},
        }
        if marker is not None:
            payload["app_signals"] = marker
        event_id = uuid4()
        for log in (postgres, memory):
            await log.append(
                audit_id=uuid4(),
                type="decision",
                event_id=event_id,
                payload=payload,
                timestamp=start + timedelta(seconds=n),
            )
    queries = [
        DecisionQuery(origin=origin, **extra)
        for origin in ("app", "scenario", "other")
        for extra in (
            {},
            {"use_case": "pix"},
            {"outcome": "deny", "consumer_id": "bank-app"},
            {"reason_code": "DEVICE_NEW", "min_score": 5, "max_score": 60},
            {"since": start + timedelta(seconds=10), "until": start + timedelta(seconds=30)},
        )
    ]
    for query in queries:
        want = [e.event_id for e in await memory.decisions(query, limit=200)]
        got = [e.event_id for e in await postgres.decisions(query, limit=200)]
        assert got == want, query
        # Page by two with ``before`` (the sequence of each page's last row).
        paged: list[Any] = []
        before: int | None = None
        while True:
            page = await postgres.decisions(query, before=before, limit=2)
            paged += [e.event_id for e in page]
            if len(page) < 2:
                break
            before = page[-1].sequence
        assert paged == want, query
    counts = {
        o: len(await postgres.decisions(DecisionQuery(origin=o), limit=200))
        for o in ("app", "scenario", "other")
    }
    # 4 rows per marker: 2 device, 3 scenario markers (one of each with 5.8b sections), the
    # other 8 are "other".
    assert counts == {"app": 8, "scenario": 12, "other": 32}
