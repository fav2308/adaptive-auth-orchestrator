"""``operators``: keys for people who use the dashboard, each with a role (ADR-0038).

python -m orchestrator.cli operators create --operator ana --role analyst --approved-by po
python -m orchestrator.cli operators revoke <key_id> --approved-by po
python -m orchestrator.cli operators list
python -m orchestrator.cli operators seed-demo --approved-by dev   # AAO_ENVIRONMENT=local
"""

import argparse

from orchestrator.adapters.operator_keys_memory import demo_operator_key_records
from orchestrator.adapters.operator_keys_postgres import PostgresOperatorKeyRepository
from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.operator import OperatorRole, new_operator_key
from orchestrator.infra.db import create_engine


def add_operator_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    operators = groups.add_parser("operators", help="dashboard operator keys with a role")
    commands = operators.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create a key; prints it once")
    create.add_argument("--operator", required=True)
    create.add_argument("--role", required=True, choices=[r.value for r in OperatorRole])
    create.add_argument("--approved-by", required=True)
    revoke = commands.add_parser("revoke", help="revoke a key by its key_id")
    revoke.add_argument("key_id")
    revoke.add_argument("--approved-by", required=True)
    commands.add_parser("list", help="list keys (never the secrets)")
    seed = commands.add_parser(
        "seed-demo", help="load the public SYNTHETIC demo keys (AAO_ENVIRONMENT=local only)"
    )
    seed.add_argument("--approved-by", required=True)


async def run_operators(
    args: argparse.Namespace, database_url: str, environment: str, clock: Clock = utc_now
) -> str:
    if args.command == "seed-demo" and environment != "local":
        msg = "demo operator keys are public: seed-demo only runs with AAO_ENVIRONMENT=local"
        raise ValueError(msg)
    engine = create_engine(database_url)
    try:
        repo = PostgresOperatorKeyRepository(engine)
        if args.command == "create":
            plaintext, record = new_operator_key(
                args.operator, OperatorRole(args.role), args.approved_by, clock()
            )
            await repo.add(record)
            return (
                f"key_id={record.key_id} operator={record.operator_id} role={record.role}\n"
                f"{plaintext}\nStore it now: only its hash is kept, it cannot be shown again."
            )
        if args.command == "revoke":
            revoked = await repo.revoke(args.key_id, args.approved_by, clock())
            return f"key {args.key_id} {'revoked' if revoked else 'was already revoked'}"
        if args.command == "list":
            lines = [
                f"{k.key_id}\t{k.operator_id}\t{k.role}\tcreated={k.created_at.isoformat()}\t"
                f"approved_by={k.approved_by}\t"
                f"{'revoked=' + k.revoked_at.isoformat() if k.revoked_at else 'active'}"
                for k in await repo.all()
            ]
            return "\n".join(lines) or "no operator keys"
        lines = []
        for record in demo_operator_key_records(args.approved_by):
            added = await repo.add(record)
            lines.append(f"{record.operator_id}: {'loaded' if added else 'already loaded'}")
        return "\n".join(lines)
    finally:
        await engine.dispose()
