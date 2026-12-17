"""In-memory versioned price catalog, plus the loader for price files (TOML).

The SYNTHETIC catalog shipped with the package lives in ``orchestrator/catalogs/prices``.
"""

import tomllib
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from orchestrator.domain.pricing import (
    PriceEntry,
    PriceVersion,
    check_new_version,
    entries_of,
    price_at,
)

CATALOGS_DIR = Path(__file__).resolve().parent.parent / "catalogs"
SYNTHETIC_PRICE_FILE = CATALOGS_DIR / "prices/synthetic-2026-12.toml"
SYNTHETIC_PRICE_VERSION = "synthetic-2026-12"
#: Every SYNTHETIC price version, loaded in this order (LLM prices are their own version).
SYNTHETIC_PRICE_FILES: tuple[Path, ...] = (
    SYNTHETIC_PRICE_FILE,
    CATALOGS_DIR / "prices/synthetic-llm-2026-12.toml",
    CATALOGS_DIR / "prices/synthetic-sim-2026-12.toml",
    CATALOGS_DIR / "prices/synthetic-bureau-2026-12.toml",
)


class InMemoryPriceCatalog:
    """Answers ``price_for`` from loaded versions. Versions are validated as they load."""

    def __init__(self, versions: Iterable[PriceVersion] = ()) -> None:
        self._versions: list[PriceVersion] = []
        self._entries: list[PriceEntry] = []
        for version in versions:
            self.add(version)

    @property
    def versions(self) -> tuple[PriceVersion, ...]:
        return tuple(self._versions)

    def add(self, version: PriceVersion) -> bool:
        """Add a version; ``False`` if it was already loaded identically."""
        if not check_new_version(self._versions, version):
            return False
        self._versions.append(version)
        self._entries.extend(entries_of([version]))
        return True

    def price_for(self, item: str, provider: str, at: datetime) -> PriceEntry:
        return price_at(self._entries, item, provider, at)


def load_price_file(path: Path, approved_by: str) -> PriceVersion:
    """Parse a price file. Numbers are read as Decimal, never float."""
    data = tomllib.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    return PriceVersion.model_validate({**data, "approved_by": approved_by})


def synthetic_price_catalog() -> InMemoryPriceCatalog:
    return InMemoryPriceCatalog(
        [load_price_file(path, "repository") for path in SYNTHETIC_PRICE_FILES]
    )
