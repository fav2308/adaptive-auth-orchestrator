"""Provider SLA catalogs (TOML) shipped with the package (ADR-0030).

A contract changes by a new file with a later ``valid_from``, reviewed like code; a file is
never edited once released. The SYNTHETIC catalogs live in ``orchestrator/catalogs/slas``.
"""

import tomllib
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from orchestrator.adapters.price_catalog_memory import CATALOGS_DIR
from orchestrator.domain.sla import SlaCatalog

SLAS_DIR = CATALOGS_DIR / "slas"


def load_sla_file(path: Path) -> SlaCatalog:
    with path.open("rb") as handle:
        return SlaCatalog.model_validate(tomllib.load(handle))


def shipped_sla_catalogs(directory: Path = SLAS_DIR) -> tuple[SlaCatalog, ...]:
    """Every catalog in ``directory``, oldest first; versions must be unique."""
    catalogs = sorted(
        (load_sla_file(p) for p in sorted(directory.glob("*.toml"))), key=lambda c: c.valid_from
    )
    versions = [c.sla_version for c in catalogs]
    if len(versions) != len(set(versions)):
        msg = f"duplicate SLA versions in {directory}"
        raise ValueError(msg)
    if not catalogs:
        msg = f"no SLA catalog in {directory}"
        raise ValueError(msg)
    return tuple(catalogs)


def select_sla(
    catalogs: Iterable[SlaCatalog], *, version: str | None = None, at: datetime | None = None
) -> SlaCatalog:
    """The catalog named ``version``, else the latest one valid at ``at`` (else the latest)."""
    ordered = sorted(catalogs, key=lambda c: c.valid_from)
    if version is not None:
        for catalog in ordered:
            if catalog.sla_version == version:
                return catalog
        known = ", ".join(c.sla_version for c in ordered)
        msg = f"unknown SLA version {version!r} (known: {known})"
        raise ValueError(msg)
    valid = [c for c in ordered if at is None or c.valid_from <= at]
    if not valid:
        msg = f"no SLA catalog valid at {at.isoformat() if at else 'any time'}"
        raise ValueError(msg)
    return valid[-1]
