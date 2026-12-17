"""``otp`` commands of the operator CLI: OTP suspension after a failed face (ADR-0027).

    python -m orchestrator.cli otp status <subject_id>
    python -m orchestrator.cli otp restore <subject_id> --by analyst-01

A suspension never expires: it is lifted by a passed face challenge or, after a manual
analysis, by ``restore``, which is append-only and names the analyst.
"""

import argparse
from collections.abc import Sequence

from orchestrator.adapters.postgres_store import PostgresChallengeStore, PostgresDecisionJournal
from orchestrator.application.otp_suspension import OtpSuspensionService
from orchestrator.domain.otp_suspension import OtpSuspensionEvent, is_suspended
from orchestrator.infra.db import create_engine


def add_otp_commands(groups: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    otp = groups.add_parser("otp", help="OTP suspension after a failed face (ADR-0027)")
    commands = otp.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="a subject's suspension history and state")
    status.add_argument("subject_id")
    restore = commands.add_parser("restore", help="lift a suspension after manual analysis")
    restore.add_argument("subject_id")
    restore.add_argument("--by", required=True, help="analyst (no e-mail: a username)")


async def run_otp(args: argparse.Namespace, url: str) -> str:
    engine = create_engine(url)
    try:
        service = OtpSuspensionService(
            suspensions=PostgresChallengeStore(engine), journal=PostgresDecisionJournal(engine)
        )
        if args.command == "restore":
            event = await service.restore(args.subject_id, reviewer=args.by)
            return f"OTP restored for subject {event.subject_id} by {event.reviewer}"
        return format_history(args.subject_id, await service.history(args.subject_id))
    finally:
        await engine.dispose()


def format_history(subject_id: str, events: Sequence[OtpSuspensionEvent]) -> str:
    state = "suspended" if is_suspended(events) else "active"
    lines = [f"subject {subject_id}: OTP {state}"]
    for e in events:
        cause = f"challenge {e.challenge_id}" if e.challenge_id else f"analyst {e.reviewer}"
        lines.append(f"  {e.occurred_at.isoformat()}\t{e.kind.value}\t{cause}")
    return "\n".join(lines)
