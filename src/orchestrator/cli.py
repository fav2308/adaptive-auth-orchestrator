"""Operator CLI: ``python -m orchestrator.cli <group> <command>``.

Catalog changes (prices, consumers, API keys, policies) are reviewed as files in the repository
and loaded with the name of the approver (no admin API in Phase 2, product decision D).
"""

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import duckdb
from redis.asyncio import Redis
from redis.exceptions import RedisError

from orchestrator.adapters import lake_generator
from orchestrator.adapters.api_keys_memory import demo_api_key_records
from orchestrator.adapters.api_keys_postgres import PostgresApiKeyRepository
from orchestrator.adapters.consumer_registry_memory import (
    SYNTHETIC_CONSUMER_FILE,
    SYNTHETIC_CONSUMERS,
    load_consumer_file,
)
from orchestrator.adapters.consumer_registry_postgres import PostgresConsumerRepository
from orchestrator.adapters.feature_store_redis import RedisFeatureStore
from orchestrator.adapters.lake_backtest import LakeBacktestSource
from orchestrator.adapters.lake_features import compute_snapshot
from orchestrator.adapters.llm_tracer_langfuse import LangfuseError
from orchestrator.adapters.policy_registry_memory import (
    DEFAULT_ACTIVE_VERSION,
    POLICIES_DIR,
    SYNTHETIC_POLICY_FILES,
    load_policy_file,
)
from orchestrator.adapters.policy_registry_postgres import PostgresPolicyRepository
from orchestrator.adapters.postgres_store import PostgresAuditLog, PostgresCostLedger
from orchestrator.adapters.price_catalog_memory import (
    SYNTHETIC_PRICE_FILES,
    load_price_file,
    synthetic_price_catalog,
)
from orchestrator.adapters.price_catalog_postgres import PostgresPriceRepository
from orchestrator.agents.case_review import CaseNotFoundError, OpinionUnavailableError
from orchestrator.agents.pattern_investigator import InvestigationUnavailableError
from orchestrator.agents.policy_optimizer import (
    OptimizationUnavailableError,
    PolicyNotFoundError,
)
from orchestrator.application.backtest import (
    SCORERS,
    Backtester,
    BacktestReport,
    Candidate,
    Replayed,
    render_markdown,
)
from orchestrator.application.clock import utc_now
from orchestrator.application.identity import new_key as new_pii_key
from orchestrator.application.lake_export import LakeDivergedError, LakeExporter
from orchestrator.application.otp_suspension import NotSuspendedError
from orchestrator.application.review_load import (
    ReviewLoadCollector,
    build_review_load,
    render_review_load,
)
from orchestrator.application.shadow_report import ShadowCriteria
from orchestrator.application.shadow_report import build_report as build_shadow_report
from orchestrator.application.shadow_report import render_markdown as render_shadow_report
from orchestrator.bootstrap import llm_client
from orchestrator.cli_operators import add_operator_commands, run_operators
from orchestrator.cli_optimize import add_optimize_command, run_optimize
from orchestrator.cli_otp import add_otp_commands, run_otp
from orchestrator.cli_patterns import add_pattern_commands, run_investigate, run_scan
from orchestrator.cli_providers import SlaBreachAlertError, add_provider_commands, run_providers
from orchestrator.cli_review import add_review_commands, run_review
from orchestrator.cli_tracing import add_tracing_commands, run_tracing
from orchestrator.config import get_settings
from orchestrator.domain.api_key import new_key
from orchestrator.domain.attack_matrix import ATTACK_MATRICES, ATTACK_MATRIX_V3
from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.pix_review import PixReviewDeadline
from orchestrator.domain.policy_lifecycle import (
    PolicyLifecycleError,
    PolicyStatus,
    PolicyTransition,
    content_hash,
)
from orchestrator.domain.pricing import PriceCatalogError
from orchestrator.infra.db import create_engine
from orchestrator.infra.lake import (
    LakeBusyError,
    LakeExistsError,
    ParquetLakeSink,
    export_lock,
    open_lake,
    write_lake,
)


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


def _generate_lake(args: argparse.Namespace) -> str:
    end_date = args.end_date or utc_now().astimezone(lake_generator.BRASILIA).date()
    config = lake_generator.LakeConfig(
        seed=args.seed,
        subjects=args.subjects,
        events=args.events,
        days=args.days,
        end_date=end_date,
        fraud_rate=args.fraud_rate,
    )
    batch = lake_generator.generate(config)
    path = write_lake(batch, args.out, overwrite=args.overwrite)
    manifest = batch.manifest()
    lines = [
        f"SYNTHETIC lake written to {path} ({manifest['rows']} events, seed {config.seed})",
        f"window (UTC): {manifest['window_utc'][0]} .. {manifest['window_utc'][1]}",
        f"fraud: {manifest['fraud_rows']} events in {manifest['attacks']} attacks",
        *(f"  {name}: {count}" for name, count in manifest["scenarios"].items()),
    ]
    return "\n".join(lines)


async def _export_lake(database_url: str, root: Path, batch_size: int) -> str:
    engine = create_engine(database_url)
    try:
        with export_lock(root):
            exporter = LakeExporter(
                audit=PostgresAuditLog(engine),
                costs=PostgresCostLedger(engine),
                sink=ParquetLakeSink(root),
                batch_size=batch_size,
            )
            result = await exporter.export()
    finally:
        await engine.dispose()
    lines = []
    if result.discarded_files:
        lines.append(f"discarded {result.discarded_files} files of an interrupted export")
    if result.after == result.before:
        lines.append(f"lake {root} is up to date (audit sequence {result.after or 0})")
    else:
        lines.append(
            f"exported audit sequences {(result.before or 0) + 1}..{result.after} to {root}"
        )
        lines.extend(f"  {table}: {count}" for table, count in result.rows.items())
    return "\n".join(lines)


def _query_lake(root: Path, sql: str) -> str:
    connection = open_lake(root)
    try:
        cursor = connection.execute(sql)
        header = [column[0] for column in cursor.description or ()]
        rows = cursor.fetchall()
    finally:
        connection.close()
    lines = ["\t".join(header)]
    lines.extend("\t".join("" if v is None else str(v) for v in row) for row in rows)
    return "\n".join(lines)


def _feature_store(args: argparse.Namespace) -> RedisFeatureStore:
    settings = get_settings()
    client = Redis.from_url(args.redis_url or settings.redis_url)
    return RedisFeatureStore(client, ttl=timedelta(hours=settings.feature_ttl_hours))


async def _features(args: argparse.Namespace) -> str:
    store = _feature_store(args)
    if args.command == "materialize":
        as_of = args.as_of or utc_now()
        if as_of.tzinfo is None:
            msg = "--as-of needs a time zone, e.g. 2026-12-16T03:00:00+00:00"
            raise ValueError(msg)
        connection = open_lake(args.lake)
        try:
            snapshot = compute_snapshot(connection, as_of)
        finally:
            connection.close()
        written = await store.load(snapshot)
        return (
            f"{snapshot.feature_set_version} as of {as_of.isoformat()}: "
            f"{len(snapshot.subjects)} subjects, {len(snapshot.devices)} devices "
            f"({written} keys written)"
        )
    found = await (store.subject(args.id) if args.kind == "subject" else store.device(args.id))
    if found is None:
        return f"{args.kind} {args.id}: unknown (no features)"
    return found.model_dump_json(indent=2)


DEFAULT_CANDIDATES = (
    "rules-v1:policy-v1",
    "rules-v2:policy-v1",
    "rules-v3:policy-v1",
    "rules-v3:policy-v3",
    "rules-v3:policy-v4",
    "rules-v3:policy-v5",
)


def _candidates(specs: Sequence[str]) -> list[Candidate]:
    candidates = []
    for spec in specs:
        scorer, _, policy = spec.partition(":")
        if scorer not in SCORERS:
            msg = f"unknown scorer {scorer!r} (known: {', '.join(SCORERS)})"
            raise ValueError(msg)
        path = POLICIES_DIR / f"{policy}.toml"
        if not policy or not path.is_file():
            msg = f"unknown policy {policy!r} in {spec!r} (files in {POLICIES_DIR})"
            raise ValueError(msg)
        candidates.append(Candidate(SCORERS[scorer], load_policy_file(path)))
    return candidates


def _replay(
    args: argparse.Namespace,
    candidates: list[Candidate],
    observer: Callable[[Replayed], None] | None = None,
) -> BacktestReport:
    if args.days < 1 or not 1 <= args.refresh_hours <= 24 or 24 % args.refresh_hours:
        msg = "--days must be at least 1 and --refresh-hours divide 24"
        raise ValueError(msg)
    connection = open_lake(args.lake)
    try:
        source = LakeBacktestSource(connection)
        span = source.span()
        if span is None:
            msg = f"no labeled events (auth_events) in {args.lake}"
            raise ValueError(msg)
        last_day = args.end_date or span[1].date()
        end = datetime.combine(last_day + timedelta(days=1), time(), tzinfo=UTC)
        start = max(end - timedelta(days=args.days), _day_start(span[0]))
        since = args.face_bureau_since
        return Backtester(
            source=source,
            consumers=SYNTHETIC_CONSUMERS,
            prices=synthetic_price_catalog(),
            attack_matrix=ATTACK_MATRICES[args.attack_matrix],
            face_bureau_since=datetime.combine(since, time(), tzinfo=UTC) if since else None,
            observer=observer,
        ).run(
            candidates,
            start,
            end,
            refresh=timedelta(hours=args.refresh_hours),
            priced_at=utc_now(),
        )
    finally:
        connection.close()


def _backtest(args: argparse.Namespace) -> str:
    report = _replay(args, _candidates(args.candidate or DEFAULT_CANDIDATES))
    if args.json:
        args.json.write_text(report.model_dump_json(indent=2) + "\n")
    return render_markdown(report)


def _review_load(args: argparse.Namespace) -> str:
    if args.handle_minutes <= 0 or not 0 < args.service_level < 1:
        msg = "--handle-minutes must be positive and --service-level in (0, 1)"
        raise ValueError(msg)
    (candidate,) = _candidates([args.candidate])
    settings = get_settings()
    rule = PixReviewDeadline(
        day_minutes=settings.pix_review_deadline_day_minutes,
        night_minutes=settings.pix_review_deadline_night_minutes,
    )
    if args.handle_minutes > min(rule.day_minutes, rule.night_minutes):
        msg = "--handle-minutes must fit in the shortest review deadline"
        raise ValueError(msg)
    collector = ReviewLoadCollector(candidate.name)
    replay = _replay(args, [candidate], collector)
    report = build_review_load(
        collector,
        rule,
        start=replay.start,
        end=replay.end,
        handle_minutes=args.handle_minutes,
        service_level=args.service_level,
    )
    if args.json:
        args.json.write_text(report.model_dump_json(indent=2) + "\n")
    return render_review_load(report)


def _shadow_report(args: argparse.Namespace) -> str:
    criteria = ShadowCriteria(
        review_capacity_per_day=args.review_capacity,
        min_days=args.min_days,
        max_p95_latency_ms=args.max_p95_ms,
        max_error_rate=args.max_error_rate,
    )
    connection = open_lake(args.lake)
    try:
        report = build_shadow_report(connection, criteria, args.version)
    finally:
        connection.close()
    if args.json:
        args.json.write_text(report.model_dump_json(indent=2) + "\n")
    return render_shadow_report(report)


def _day_start(at: datetime) -> datetime:
    return datetime.combine(at.astimezone(UTC).date(), time(), tzinfo=UTC)


def _add_backtest_command(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    backtest = groups.add_parser(
        "backtest", help="replay the SYNTHETIC lake through scorer+policy candidates"
    )
    _add_replay_args(backtest)
    backtest.add_argument(
        "--candidate",
        action="append",
        metavar="SCORER:POLICY",
        help="e.g. rules-v2:policy-v1; repeat; the first is the baseline "
        f"(default: {' '.join(DEFAULT_CANDIDATES)})",
    )
    backtest.add_argument("--json", type=Path, help="also write the full report as JSON")
    load = groups.add_parser(
        "review-load",
        help="analysts needed by hour for held Pix deadlines (ADR-0034), from a lake replay",
    )
    _add_replay_args(load)
    load.add_argument("--candidate", default="rules-v3:policy-v5", metavar="SCORER:POLICY")
    load.add_argument(
        "--handle-minutes", type=float, default=10.0, help="mean analyst time per case"
    )
    load.add_argument(
        "--service-level",
        type=float,
        default=0.95,
        help="share of held Pix decided by the deadline",
    )
    load.add_argument("--json", type=Path, help="also write the full report as JSON")


def _add_replay_args(backtest: argparse.ArgumentParser) -> None:
    backtest.add_argument("--lake", type=Path, default=Path("data/lake"))
    backtest.add_argument("--days", type=int, default=14, help="last N days of the lake")
    backtest.add_argument(
        "--end-date", type=date.fromisoformat, help="last UTC day replayed (default: last in lake)"
    )
    backtest.add_argument(
        "--refresh-hours",
        type=int,
        default=24,
        help="features are recomputed every N hours, like a batch materialization",
    )
    backtest.add_argument(
        "--attack-matrix",
        choices=sorted(ATTACK_MATRICES),
        default=ATTACK_MATRIX_V3.version,
        help="which factors each attack defeats (ADR-0025, ADR-0031, ADR-0032)",
    )
    backtest.add_argument(
        "--face-bureau-since",
        type=date.fromisoformat,
        help="counterfactual face-bureau go-live (UTC date): accounts opened since then have "
        "a bureau-checked face (default: not live)",
    )


def _add_feature_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    features = groups.add_parser("features", help="behavioral features (lake → Redis)")
    features.add_argument("--redis-url", help="defaults to AAO_REDIS_URL")
    commands = features.add_subparsers(dest="command", required=True)
    materialize = commands.add_parser(
        "materialize", help="compute features from the lake and load them into Redis"
    )
    materialize.add_argument("--lake", type=Path, default=Path("data/lake"))
    materialize.add_argument(
        "--as-of",
        type=datetime.fromisoformat,
        help="instant the features describe, ISO 8601 with time zone (default: now)",
    )
    get = commands.add_parser("get", help="show the stored features of a subject or device")
    get.add_argument("kind", choices=("subject", "device"))
    get.add_argument("id")


def _add_lake_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    lake = groups.add_parser("lake", help="local SYNTHETIC lake (Parquet + DuckDB)")
    commands = lake.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="generate a SYNTHETIC lake (seeded)")
    generate.add_argument("--out", type=Path, default=Path("data/lake"))
    generate.add_argument("--seed", type=int, default=42)
    generate.add_argument("--subjects", type=int, default=50_000)
    generate.add_argument("--events", type=int, default=500_000)
    generate.add_argument("--days", type=int, default=90)
    generate.add_argument(
        "--end-date",
        type=date.fromisoformat,
        help="last day of the window, YYYY-MM-DD (default: today in Brasília)",
    )
    generate.add_argument("--fraud-rate", type=float, default=0.005)
    generate.add_argument(
        "--overwrite", action="store_true", help="replace a lake previously written here"
    )
    export = commands.add_parser(
        "export", help="export new audit entries, decisions, costs and attempts from Postgres"
    )
    export.add_argument("--out", type=Path, default=Path("data/lake"))
    export.add_argument("--batch-size", type=int, default=10_000)
    query = commands.add_parser("query", help="run SQL (DuckDB) on the lake; prints TSV")
    query.add_argument("sql")
    query.add_argument("--lake", type=Path, default=Path("data/lake"))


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
    add_optimize_command(commands)
    report = commands.add_parser(
        "shadow-report",
        help="divergence, added reviews, cost and latency of a shadow policy (from the lake)",
    )
    report.add_argument("--lake", type=Path, default=Path("data/lake"))
    report.add_argument("--version", help="shadow policy version (default: the latest shadowed)")
    report.add_argument(
        "--review-capacity",
        type=int,
        required=True,
        help="manual reviews the team can absorb per day (promotion criterion)",
    )
    report.add_argument("--min-days", type=float, default=14.0)
    report.add_argument("--max-p95-ms", type=int, default=300)
    report.add_argument("--max-error-rate", type=Decimal, default=Decimal("0.01"))
    report.add_argument("--json", type=Path, help="also write the full report as JSON")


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
    add_pattern_commands(groups)
    _add_lake_commands(groups)
    _add_feature_commands(groups)
    _add_backtest_command(groups)
    add_review_commands(groups)
    add_otp_commands(groups)
    add_provider_commands(groups)
    add_tracing_commands(groups)
    add_operator_commands(groups)
    groups.add_parser(
        "pii-key", help="print a new random 32-byte key, base64, for the CPF keys (ADR-0051)"
    )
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
    if args.group == "pii-key":
        return new_pii_key()
    if args.group == "review":
        settings = get_settings()
        return await run_review(args, url, settings, llm_client(settings))
    if args.group == "otp":
        return await run_otp(args, url)
    if args.group == "features":
        return await _features(args)
    if args.group == "backtest":
        return _backtest(args)
    if args.group == "review-load":
        return _review_load(args)
    if args.group == "patterns":
        if args.command == "scan":
            return run_scan(args)
        settings = get_settings()
        return await run_investigate(args, url, settings, llm_client(settings))
    if args.group == "providers":
        return await run_providers(args)
    if args.group == "operators":
        return await run_operators(args, url, get_settings().environment)
    if args.group == "tracing":
        return await run_tracing(args, get_settings())
    if args.group == "lake":
        if args.command == "export":
            if args.batch_size < 1:
                msg = "--batch-size must be at least 1"
                raise ValueError(msg)
            return await _export_lake(url, args.out, args.batch_size)
        if args.command == "query":
            return _query_lake(args.lake, args.sql)
        return _generate_lake(args)
    if args.group == "apikeys":
        return await _run_keys(args, url)
    if args.group == "policies":
        if args.command == "shadow-report":
            return _shadow_report(args)
        if args.command == "optimize":
            settings = get_settings()
            return await run_optimize(args, url, settings, llm_client(settings))
        return await _policies(args, url)
    prices = args.group == "prices"
    if args.command == "list":
        return await (_list_prices(url) if prices else _list_consumers(url))
    if args.command == "seed" and prices:
        outputs = [await _load_prices(url, p, args.approved_by) for p in SYNTHETIC_PRICE_FILES]
        return "\n".join(outputs)
    path = SYNTHETIC_CONSUMER_FILE if args.command == "seed" else args.path
    loader = _load_prices if prices else _load_consumers
    return await loader(url, path, args.approved_by)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    url: str = args.database_url or get_settings().database_url
    try:
        output = asyncio.run(_run(args, url))
    except SlaBreachAlertError as alert:
        print(alert.report)
        print(f"alert: {alert}", file=sys.stderr)
        return 2
    except (
        PriceCatalogError,
        PolicyLifecycleError,
        LakeExistsError,
        LakeBusyError,
        LakeDivergedError,
        duckdb.Error,
        RedisError,
        ValueError,
        OSError,
        KeyError,
        CaseNotFoundError,
        OpinionUnavailableError,
        PolicyNotFoundError,
        OptimizationUnavailableError,
        InvestigationUnavailableError,
        DuplicateEntryError,
        NotSuspendedError,
        LangfuseError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
