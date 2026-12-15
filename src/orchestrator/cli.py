"""Operator CLI: ``python -m orchestrator.cli <group> <command>``.

Catalog changes (prices, consumers, API keys, policies) are reviewed as files in the repository
and loaded with the name of the approver (no admin API in Phase 2, product decision D).
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from orchestrator.adapters.api_keys_memory import demo_api_key_records
from orchestrator.adapters.api_keys_postgres import PostgresApiKeyRepository
from orchestrator.adapters.consumer_registry_memory import (
    SYNTHETIC_CONSUMER_FILE,
    load_consumer_file,
)
from orchestrator.adapters.consumer_registry_postgres import PostgresConsumerRepository
from orchestrator.adapters.policy_registry_memory import (
    DEFAULT_ACTIVE_VERSION,
    SYNTHETIC_POLICY_FILES,
    load_policy_file,
)
from orchestrator.adapters.policy_registry_postgres import PostgresPolicyRepository
from orchestrator.adapters.price_catalog_memory import SYNTHETIC_PRICE_FILE, load_price_file
from orchestrator.adapters.price_catalog_postgres import PostgresPriceRepository
from orchestrator.application.clock import utc_now
from orchestrator.config import get_settings
from orchestrator.domain.api_key import new_key
from orchestrator.domain.policy_lifecycle import (
    PolicyLifecycleError,
    PolicyStatus,
    PolicyTransition,
    content_hash,
)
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


async def _load_consumers(database_url: str, path: Path, approved_by: str) -> str:
    proposed = load_consumer_file(path, approved_by)
    engine = create_engine(database_url)
    try:
        repo = PostgresConsumerRepository(engine)
        now = utc_now()
        lines = []
        for consumer in proposed:
            record = await repo.add(consumer, now)
            state = f"version {record.version} loaded" if record else "unchanged"
            lines.append(f"{consumer.consumer_id}: {state}")
    finally:
        await engine.dispose()
    return "\n".join(lines) or "no consumers in file"


async def _list_consumers(database_url: str) -> str:
    engine = create_engine(database_url)
    try:
        consumers = await PostgresConsumerRepository(engine).latest()
    finally:
        await engine.dispose()
    lines = [
        f"{c.consumer_id}\tv{c.version}\t{c.cost_center}\t{c.business_unit}\t"
        f"active={c.active}\tuse_cases={','.join(sorted(c.allowed_use_cases))}\t"
        f"overrides={','.join(sorted(c.policy_overrides)) or '-'}\tapproved_by={c.approved_by}"
        for c in consumers
    ]
    return "\n".join(lines) or "no consumers loaded"


async def _create_key(database_url: str, consumer_id: str, approved_by: str) -> str:
    engine = create_engine(database_url)
    try:
        known = {c.consumer_id for c in await PostgresConsumerRepository(engine).latest()}
        if consumer_id not in known:
            msg = f"consumer {consumer_id!r} is not registered"
            raise ValueError(msg)
        plaintext, record = new_key(consumer_id, approved_by, utc_now())
        await PostgresApiKeyRepository(engine).add(record)
    finally:
        await engine.dispose()
    return (
        f"key_id={record.key_id} consumer={consumer_id}\n{plaintext}\n"
        "Store it now: only its hash is kept, it cannot be shown again."
    )


async def _revoke_key(database_url: str, key_id: str, approved_by: str) -> str:
    engine = create_engine(database_url)
    try:
        revoked = await PostgresApiKeyRepository(engine).revoke(key_id, approved_by, utc_now())
    finally:
        await engine.dispose()
    return f"key {key_id} {'revoked' if revoked else 'was already revoked'}"


async def _list_keys(database_url: str) -> str:
    engine = create_engine(database_url)
    try:
        keys = await PostgresApiKeyRepository(engine).all()
    finally:
        await engine.dispose()
    lines = [
        f"{k.key_id}\t{k.consumer_id}\tcreated={k.created_at.isoformat()}\t"
        f"approved_by={k.approved_by}\t"
        f"{'revoked=' + k.revoked_at.isoformat() if k.revoked_at else 'active'}"
        for k in keys
    ]
    return "\n".join(lines) or "no API keys"


async def _seed_demo_keys(database_url: str, approved_by: str) -> str:
    engine = create_engine(database_url)
    try:
        repo = PostgresApiKeyRepository(engine)
        lines = []
        for record in demo_api_key_records(approved_by):
            added = await repo.add(record)
            lines.append(f"{record.consumer_id}: {'loaded' if added else 'already loaded'}")
    finally:
        await engine.dispose()
    return "\n".join(lines)


def _describe(changes: tuple[PolicyTransition, ...]) -> str:
    return "\n".join(
        f"{t.version}: {t.from_status.value if t.from_status else '-'} -> {t.to_status.value}"
        for t in changes
    )


async def _policies(args: argparse.Namespace, url: str) -> str:
    engine = create_engine(url)
    try:
        repo = PostgresPolicyRepository(engine)
        now = utc_now()
        if args.command in ("load", "seed"):
            paths = SYNTHETIC_POLICY_FILES if args.command == "seed" else (args.path,)
            lines = []
            for path in paths:
                policy = load_policy_file(path)
                added = await repo.register(policy, args.approved_by, now)
                lines.append(f"{policy.version}: {'registered as draft' if added else 'unchanged'}")
            statuses = {p.version: s for p, s in await repo.overview()}
            if args.command == "seed" and PolicyStatus.ACTIVE not in statuses.values():
                changes = await repo.transition(
                    DEFAULT_ACTIVE_VERSION, PolicyStatus.ACTIVE, args.approved_by, now
                )
                lines.append(_describe(changes))
            return "\n".join(lines)
        if args.command in _TARGETS:
            changes = await repo.transition(
                args.version, _TARGETS[args.command], args.approved_by, now
            )
            return _describe(changes)
        if args.command == "history":
            return (
                "\n".join(
                    f"{t.changed_at.isoformat()}\t{t.version}\t"
                    f"{t.from_status.value if t.from_status else '-'} -> {t.to_status.value}\t"
                    f"approved_by={t.approved_by}"
                    for t in await repo.history()
                )
                or "no policy changes"
            )
        return (
            "\n".join(
                f"{p.version}\t{s.value}\tsha256={content_hash(p)[:12]}"
                for p, s in await repo.overview()
            )
            or "no policies registered"
        )
    finally:
        await engine.dispose()


_TARGETS = {
    "shadow": PolicyStatus.SHADOW,
    "activate": PolicyStatus.ACTIVE,
    "unshadow": PolicyStatus.DRAFT,
}


def _add_policy_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    policies = groups.add_parser("policies", help="versioned policies: draft, shadow, active")
    commands = policies.add_subparsers(dest="command", required=True)
    load = commands.add_parser("load", help="register a policy file (TOML) as draft")
    load.add_argument("path", type=Path)
    load.add_argument("--approved-by", required=True)
    seed = commands.add_parser(
        "seed", help=f"register the shipped policies; activate {DEFAULT_ACTIVE_VERSION} if none"
    )
    seed.add_argument("--approved-by", required=True)
    helps = {
        "shadow": "evaluate a draft in shadow (results go to the audit trail only)",
        "activate": "make a version active (the current one is retired; also rollback)",
        "unshadow": "stop shadowing a version (back to draft)",
    }
    for name, text in helps.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("version")
        command.add_argument("--approved-by", required=True)
    commands.add_parser("list", help="list versions and their status")
    commands.add_parser("history", help="list every status change")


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

    consumers = groups.add_parser("consumers", help="versioned consumer registry")
    commands = consumers.add_subparsers(dest="command", required=True)
    c_load = commands.add_parser("load", help="load a consumer registry file (TOML)")
    c_load.add_argument("path", type=Path)
    c_load.add_argument("--approved-by", required=True)
    c_seed = commands.add_parser(
        "seed", help="load the SYNTHETIC registry shipped with the package"
    )
    c_seed.add_argument("--approved-by", required=True)
    commands.add_parser("list", help="list the current version of each consumer")

    keys = groups.add_parser("apikeys", help="per-consumer API keys (hash only)")
    k_commands = keys.add_subparsers(dest="command", required=True)
    k_create = k_commands.add_parser("create", help="create a key; prints it once")
    k_create.add_argument("--consumer", required=True)
    k_create.add_argument("--approved-by", required=True)
    k_revoke = k_commands.add_parser("revoke", help="revoke a key by its key_id")
    k_revoke.add_argument("key_id")
    k_revoke.add_argument("--approved-by", required=True)
    k_commands.add_parser("list", help="list keys (never the secrets)")
    k_seed = k_commands.add_parser(
        "seed-demo", help="load the public SYNTHETIC demo keys (AAO_ENVIRONMENT=local only)"
    )
    k_seed.add_argument("--approved-by", required=True)
    _add_policy_commands(groups)
    return parser


async def _run_keys(args: argparse.Namespace, url: str) -> str:
    if args.command == "create":
        return await _create_key(url, args.consumer, args.approved_by)
    if args.command == "revoke":
        return await _revoke_key(url, args.key_id, args.approved_by)
    if args.command == "list":
        return await _list_keys(url)
    if get_settings().environment != "local":
        msg = "demo keys are public: seed-demo only runs with AAO_ENVIRONMENT=local"
        raise ValueError(msg)
    return await _seed_demo_keys(url, args.approved_by)


async def _run(args: argparse.Namespace, url: str) -> str:
    if args.group == "apikeys":
        return await _run_keys(args, url)
    if args.group == "policies":
        return await _policies(args, url)
    prices = args.group == "prices"
    if args.command == "list":
        return await (_list_prices(url) if prices else _list_consumers(url))
    if args.command == "seed":
        path = SYNTHETIC_PRICE_FILE if prices else SYNTHETIC_CONSUMER_FILE
    else:
        path = args.path
    loader = _load_prices if prices else _load_consumers
    return await loader(url, path, args.approved_by)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    url: str = args.database_url or get_settings().database_url
    try:
        output = asyncio.run(_run(args, url))
    except (PriceCatalogError, PolicyLifecycleError, ValueError, OSError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
