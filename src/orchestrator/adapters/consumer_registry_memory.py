"""In-memory consumer registry and the loader for registry files (TOML).

The SYNTHETIC registry shipped with the package lives in ``orchestrator/catalogs/consumers``.
"""

import tomllib
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path
from typing import Any

from orchestrator.adapters.price_catalog_memory import CATALOGS_DIR
from orchestrator.domain.consumer import Consumer, next_version
from orchestrator.domain.enums import AssuranceLevel

SYNTHETIC_CONSUMER_FILE = CATALOGS_DIR / "consumers/synthetic.toml"


class InMemoryConsumerRegistry:
    """Latest version of each consumer; ``add`` appends a version only when data changed."""

    def __init__(self, consumers: Iterable[Consumer] = ()) -> None:
        self._consumers: dict[str, Consumer] = {}
        for consumer in consumers:
            if consumer.consumer_id in self._consumers:
                msg = f"duplicate consumer_id {consumer.consumer_id!r}"
                raise ValueError(msg)
            self._consumers[consumer.consumer_id] = consumer

    async def get(self, consumer_id: str) -> Consumer | None:
        return self._consumers.get(consumer_id)

    async def cost_centers(self) -> list[tuple[str, str]]:
        return sorted(
            {(c.cost_center, c.business_unit) for c in self._consumers.values() if c.active}
        )

    async def budget_for(self, cost_center: str) -> Decimal | None:
        budgets = [
            c.monthly_budget_brl
            for c in self._consumers.values()
            if c.active and c.cost_center == cost_center
        ]
        return sum(budgets, Decimal(0)) if budgets else None

    @property
    def consumers(self) -> tuple[Consumer, ...]:
        return tuple(self._consumers.values())

    def add(self, proposed: Consumer) -> Consumer | None:
        record = next_version(self._consumers.get(proposed.consumer_id), proposed)
        if record is not None:
            self._consumers[record.consumer_id] = record
        return record


def _parse_override(raw: dict[str, Any]) -> dict[str, Any]:
    level = raw.get("min_assurance")
    if isinstance(level, str):
        raw = {**raw, "min_assurance": AssuranceLevel[level.upper()]}
    return raw


def load_consumer_file(path: Path, approved_by: str) -> list[Consumer]:
    """Parse a registry file. Numbers are read as Decimal, never float."""
    data = tomllib.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    consumers = []
    for raw in data.get("consumers", []):
        overrides = {
            use_case: _parse_override(override)
            for use_case, override in raw.get("policy_overrides", {}).items()
        }
        consumers.append(
            Consumer.model_validate(
                {**raw, "policy_overrides": overrides, "approved_by": approved_by}
            )
        )
    ids = [c.consumer_id for c in consumers]
    if len(ids) != len(set(ids)):
        msg = f"duplicate consumer_id in {path.name}"
        raise ValueError(msg)
    return consumers


SYNTHETIC_CONSUMERS: tuple[Consumer, ...] = tuple(
    load_consumer_file(SYNTHETIC_CONSUMER_FILE, "repository")
)


def synthetic_registry() -> InMemoryConsumerRegistry:
    return InMemoryConsumerRegistry(SYNTHETIC_CONSUMERS)
