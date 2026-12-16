"""Operator CLI: ``python -m orchestrator.cli <group> <command>``.

Catalog changes are reviewed as files in the repository and loaded with the name of the
approver (no admin API in Phase 2, product decision D).
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from orchestrator.adapters.price_catalog_memory import SYNTHETIC_PRICE_FILE, load_price_file
from orchestrator.adapters.price_catalog_postgres import PostgresPriceRepository
from orchestrator.application.clock import utc_now
from orchestrator.config import get_settings
from orchestrator.domain.pricing import PriceCatalogError
from orchestrator.infra.db import create_engine


async def _load_prices(database_url: str, path: Path, approved_by: str) -> str:
    version = load_price_file(path, approved_by)
    engine = create_engine(database_url)
    try:
        added = await PostgresPriceRepository(engine).add(version, utc_now())
    finally:
        await engine.dispose()
    state = "loaded" if added else "already loaded (unchanged)"
    return f"price version {version.price_version} {state}, valid from {version.valid_from}"


async def _list_prices(database_url: str) -> str:
    engine = create_engine(database_url)
    try:
        versions = await PostgresPriceRepository(engine).versions()
    finally:
        await engine.dispose()
    lines = [
        f"{v.price_version}\tvalid_from={v.valid_from.isoformat()}\t"
        f"approved_by={v.approved_by}\titems={len(v.prices)}"
        for v in versions
    ]
    return "\n".join(lines) or "no price versions loaded"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m orchestrator.cli")
    parser.add_argument("--database-url", help="defaults to AAO_DATABASE_URL")
    groups = parser.add_subparsers(dest="group", required=True)

    prices = groups.add_parser("prices", help="versioned price catalog").add_subparsers(
        dest="command", required=True
    )
    load = prices.add_parser("load", help="load a price version file (TOML)")
    load.add_argument("path", type=Path)
    load.add_argument("--approved-by", required=True)
    seed = prices.add_parser("seed", help="load the SYNTHETIC catalog shipped with the package")
    seed.add_argument("--approved-by", required=True)
    prices.add_parser("list", help="list loaded price versions")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    url: str = args.database_url or get_settings().database_url
    try:
        if args.command == "list":
            output = asyncio.run(_list_prices(url))
        else:
            path = SYNTHETIC_PRICE_FILE if args.command == "seed" else args.path
            output = asyncio.run(_load_prices(url, path, args.approved_by))
    except (PriceCatalogError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
