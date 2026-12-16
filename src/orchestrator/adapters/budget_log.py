"""Budget alert channel: structured log warnings (paging and e-mail are out of scope)."""

import logging
from collections.abc import Sequence

from orchestrator.domain.budget import BudgetAlert

logger = logging.getLogger("orchestrator.budget")


def log_alerts(alerts: Sequence[BudgetAlert]) -> None:
    """One warning per alert, logged after the alert is stored."""
    for a in alerts:
        logger.warning(
            "budget alert: %s reached %d%% of its %s budget (spent R$ %s of R$ %s)",
            a.cost_center,
            a.threshold_pct,
            a.period,
            a.spent_brl,
            a.budget_brl,
            extra={"budget_alert": a.model_dump(mode="json")},
        )
