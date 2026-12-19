"""The history of the subject of a case under review (ADR-0044).

Earlier decisions of the same subject, newest first, with the verdict of any that was
reviewed. No subject or device id leaves this module: each item only says whether it came
from the same device as the case.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from orchestrator.domain.primitives import FROZEN
from orchestrator.domain.review import Verdict

DEFAULT_LIMIT = 20
MAX_LIMIT = 50


class HistoryItem(BaseModel):
    model_config = FROZEN

    event_id: UUID
    decided_at: datetime
    consumer_id: str
    use_case: str
    channel: str
    value_brl: str | None
    outcome: str
    score: int
    reason_codes: tuple[str, ...]
    same_device: bool
    #: The analyst's verdict, when that decision went to manual review and was decided.
    verdict: Verdict | None


class HistorySummary(BaseModel):
    model_config = FROZEN

    decisions: int
    by_outcome: dict[str, int]
    verdicts: dict[str, int]
    #: Distinct devices among the decisions shown, the case's own device included.
    devices: int


class CaseHistory(BaseModel):
    model_config = FROZEN

    items: tuple[HistoryItem, ...]
    summary: HistorySummary
    limit: int
    #: More decisions exist than were shown.
    truncated: bool


def summarize(items: Sequence[HistoryItem], device_ids: Sequence[str]) -> HistorySummary:
    """Counts over the shown decisions; ``device_ids`` holds every device seen, the case's too."""
    return HistorySummary(
        decisions=len(items),
        by_outcome=dict(Counter(item.outcome for item in items)),
        verdicts=dict(Counter(item.verdict.value for item in items if item.verdict)),
        devices=len(set(device_ids)),
    )
