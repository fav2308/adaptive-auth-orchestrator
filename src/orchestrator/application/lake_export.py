"""Incremental export of the orchestrator's facts to the lake (ADR-0014).

The audit chain is the spine: its ``sequence`` is the cursor, and every exported entry is
verified against its hash and its predecessor, so the lake only ever holds a verified prefix of
the chain. Decisions and factor attempts are flattened from the (hashed) audit payloads; cost
events are read from the ledger by the ids those payloads reference.

Running the export again exports only what is new; a crashed run leaves files that the next run
discards before it starts (the sink commits a chunk by writing its cursor last).
"""

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from orchestrator.domain.audit import GENESIS_HASH, AuditEntry, verify_segment
from orchestrator.domain.challenge import FactorAttempt
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.decision import Decision
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.review import ReviewVerdict
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.shadow import payload_divergence
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.cost_ledger import CostLedger
from orchestrator.ports.lake import (
    AUDIT_EVENTS,
    COST_EVENTS,
    DECISIONS,
    EXPORT_TABLES,
    FACTOR_ATTEMPTS,
    PROVIDER_CALLS,
    REVIEW_VERDICTS,
    ExportChunk,
    LakeSink,
)

DECISION = "decision"
CHALLENGE_TYPES = frozenset({"challenge_dispatch", "challenge_verify"})
REVIEW_VERDICT = "review_verdict"


class LakeDivergedError(Exception):
    """The lake and the database no longer describe the same audit chain."""


@dataclass(frozen=True, slots=True)
class ExportResult:
    #: Committed position before and after this run (``None``: nothing exported yet).
    before: int | None
    after: int | None
    rows: Mapping[str, int] = field(default_factory=dict)
    discarded_files: int = 0


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _money(value: object) -> Decimal | None:
    return Decimal(str(value)) if isinstance(value, str | int) else None


def audit_row(entry: AuditEntry) -> dict[str, Any]:
    return {
        "sequence": entry.sequence,
        "audit_id": str(entry.audit_id),
        "type": entry.type,
        "event_id": str(entry.event_id),
        "recorded_at": _utc(entry.timestamp),
        "hash_prev": entry.hash_prev,
        "hash": entry.hash,
        "payload": json.dumps(entry.payload, sort_keys=True, ensure_ascii=False),
    }


def decision_row(entry: AuditEntry) -> dict[str, Any]:
    """One flat row per decision, with the same signal columns as the synthetic ``auth_events``."""
    payload = entry.payload
    event = AuthEvent.model_validate(payload["event"])
    assessment = RiskAssessment.model_validate(payload["assessment"])
    decision = Decision.model_validate(payload["decision"])
    signals = assessment.signals_snapshot
    device, bureau = signals.device, signals.bureau
    shadow = payload.get("shadow")
    shadow = shadow if isinstance(shadow, dict) else {}
    shadow_codes = shadow.get("reason_codes")
    shadow_sim = shadow.get("sim_check")
    shadow_pix = shadow.get("pix_limit")
    divergence = payload_divergence(payload)
    v2 = payload.get("shadow_score")
    v2 = v2 if isinstance(v2, dict) else {}
    v2_codes = v2.get("reason_codes")
    sim = payload.get("sim_check")
    sim = sim if isinstance(sim, dict) else {}
    face = payload.get("face_enrollment")
    face = face if isinstance(face, dict) else {}
    checked_at = face.get("bureau_checked_at")
    estimate = payload.get("cost_estimate")
    estimate = estimate if isinstance(estimate, dict) else {}
    challenge_id = payload.get("challenge_id")
    app = payload.get("app_signals")
    app = app if isinstance(app, dict) else {}
    return {
        "audit_sequence": entry.sequence,
        "event_id": str(event.event_id),
        "occurred_at": _utc(event.timestamp),
        "decided_at": _utc(entry.timestamp),
        "subject_id": event.subject_id,
        "device_id": event.device_id,
        "consumer_id": event.context.consumer_id,
        "cost_center": event.context.cost_center,
        "business_unit": event.context.business_unit,
        "use_case": event.context.use_case.value,
        "channel": event.channel.value,
        "value_brl": event.value_brl,
        "device_trust_score": device.trust_score if device else None,
        "device_is_emulator": device.is_emulator if device else None,
        "device_is_rooted": device.is_rooted if device else None,
        "device_age_days": device.device_age_days if device else None,
        "device_location_mismatch": device.location_mismatch if device else None,
        "bureau_kyc_status": bureau.kyc_status.value if bureau else None,
        "bureau_fraud_flags": bureau.fraud_flags if bureau else None,
        "bureau_account_age_days": bureau.account_age_days if bureau else None,
        "network_id": event.network_id,
        "geo_lat": event.location.lat if event.location else None,
        "geo_lon": event.location.lon if event.location else None,
        "confidence": assessment.confidence,
        "degraded": signals.degraded,
        "score": assessment.score,
        "scorer_version": assessment.scorer_version,
        "risk_reason_codes": list(assessment.reason_codes),
        "outcome": decision.outcome.value,
        "required_assurance": decision.required_assurance.name.lower(),
        "selected_factor": decision.selected_factor.value if decision.selected_factor else None,
        "policy_version": decision.policy_version,
        "decision_reason_codes": list(decision.reason_codes),
        "shadow_policy_version": shadow.get("policy_version"),
        "shadow_outcome": shadow.get("outcome"),
        "shadow_diverges": shadow.get("diverges"),
        "shadow_required_assurance": shadow.get("required_assurance"),
        "shadow_selected_factor": shadow.get("selected_factor"),
        "shadow_reason_codes": shadow_codes if isinstance(shadow_codes, list) else None,
        "shadow_divergence_kind": divergence.value if divergence else None,
        "shadow_error": shadow.get("error"),
        "shadow_estimated_factor_cost_brl": _money(shadow.get("estimated_factor_cost_brl")),
        "shadow_sim_check_status": (
            shadow_sim.get("status") if isinstance(shadow_sim, dict) else None
        ),
        "shadow_pix_limit_reason": (
            shadow_pix.get("reason") if isinstance(shadow_pix, dict) else None
        ),
        "shadow_scorer_version": v2.get("scorer_version"),
        "shadow_features_available": v2.get("features_available"),
        "shadow_score": v2.get("score"),
        "shadow_score_reason_codes": v2_codes if isinstance(v2_codes, list) else None,
        "shadow_score_outcome": v2.get("outcome"),
        "shadow_score_required_assurance": v2.get("required_assurance"),
        "shadow_score_diverges": v2.get("diverges"),
        "sim_check_status": sim.get("status"),
        "sim_days_since_change": sim.get("days_since_change"),
        "face_enrolled": face.get("enrolled"),
        "face_bureau_checked_at": (
            _utc(datetime.fromisoformat(checked_at)) if isinstance(checked_at, str) else None
        ),
        "challenge_id": challenge_id if isinstance(challenge_id, str) else None,
        "consumer_version": payload.get("consumer_version"),
        "latency_ms": payload.get("latency_ms"),
        "enrichment_cost_brl": _money(estimate.get("enrichment_cost_brl")),
        "estimated_factor_cost_brl": _money(estimate.get("estimated_factor_cost_brl")),
        # Demo scenario of the app signals (ADR-0052 §3): such rows are never learned from.
        "app_scenario": app.get("scenario") if app.get("source") == "scenario" else None,
    }


def attempt_rows(entry: AuditEntry) -> list[dict[str, Any]]:
    attempts = entry.payload.get("attempts")
    rows = []
    for raw in attempts if isinstance(attempts, list) else []:
        attempt = FactorAttempt.model_validate(raw)
        rows.append(
            {
                "audit_sequence": entry.sequence,
                "event_id": str(entry.event_id),
                "challenge_id": str(attempt.challenge_id),
                "seq": attempt.seq,
                "kind": attempt.kind.value,
                "factor": attempt.factor.value,
                "result": attempt.result.value,
                "occurred_at": _utc(attempt.occurred_at),
                "provider_reference": attempt.provider_reference,
                "provider": attempt.provider,
                "provider_status": attempt.provider_status.value
                if attempt.provider_status
                else None,
                "latency_ms": attempt.latency_ms,
            }
        )
    return rows


#: Enrichment calls, in the order the enricher records them (``Signals.providers``).
_ENRICHMENT_SERVICES = ("device_lookup", "bureau_check")
_CONTEXT_KEYS = ("consumer_id", "cost_center", "business_unit", "use_case")


def _call_row(
    entry: AuditEntry,
    at: datetime,
    context: object,
    source: str,
    operation: str,
    service: str,
    call: Mapping[str, Any],
) -> dict[str, Any]:
    ctx = context if isinstance(context, Mapping) else {}
    return {
        "audit_sequence": entry.sequence,
        "event_id": str(entry.event_id),
        "called_at": _utc(at),
        "source": source,
        "operation": operation,
        "provider": call["provider"],
        "service": service,
        "status": call["status"],
        "latency_ms": call["latency_ms"],
        **{key: ctx.get(key) for key in _CONTEXT_KEYS},
    }


def _section(data: object, key: str) -> Mapping[str, Any]:
    """``data[key]`` when both are mappings, else an empty one (sections may be null)."""
    value = data.get(key) if isinstance(data, Mapping) else None
    return value if isinstance(value, Mapping) else {}


def provider_call_rows(entry: AuditEntry) -> list[dict[str, Any]]:
    """Every provider call an audit entry records, once (ADR-0030).

    Decision: device and bureau, the SIM check and the face enrollment lookup of the active
    path; a face enrollment lookup only the shadow made (it reuses the active one otherwise,
    and never asks the carrier). Challenge: each dispatch or verification that called a
    provider.
    """
    payload = entry.payload
    rows: list[dict[str, Any]] = []
    if entry.type == DECISION:
        event = _section(payload, "event")
        context = _section(event, "context")
        snapshot = _section(_section(payload, "assessment"), "signals_snapshot")
        providers = snapshot.get("providers")
        calls: list[tuple[str, str, Mapping[str, Any]]] = [
            ("decision", service, call)
            for service, call in zip(
                _ENRICHMENT_SERVICES, providers if isinstance(providers, list) else [], strict=False
            )
            if isinstance(call, Mapping)
        ]
        sim, face = _section(payload, "sim_check"), _section(payload, "face_enrollment")
        shadow_face = _section(_section(payload, "shadow"), "face_enrollment")
        if "provider" in sim:
            calls.append(("decision", "sim_swap_check", sim))
        if "provider" in face:
            calls.append(("decision", "face_enrollment", face))
        elif "provider" in shadow_face:
            calls.append(("shadow", "face_enrollment", shadow_face))
        rows.extend(
            _call_row(entry, entry.timestamp, context, source, "lookup", service, call)
            for source, service, call in calls
        )
    elif entry.type in CHALLENGE_TYPES:
        attempts = payload.get("attempts")
        for raw in attempts if isinstance(attempts, list) else []:
            attempt = FactorAttempt.model_validate(raw)
            if attempt.provider is None:
                continue
            call = {
                "provider": attempt.provider,
                "status": attempt.provider_status.value if attempt.provider_status else None,
                "latency_ms": attempt.latency_ms,
            }
            rows.append(
                _call_row(
                    entry,
                    attempt.occurred_at,
                    payload.get("context"),
                    "challenge",
                    attempt.kind.value,
                    attempt.factor.value,
                    call,
                )
            )
    return rows


def verdict_row(entry: AuditEntry) -> dict[str, Any]:
    verdict = ReviewVerdict.model_validate(
        {k: v for k, v in entry.payload.items() if k != "agreed_with_agent"}
    )
    return {
        "audit_sequence": entry.sequence,
        "event_id": str(verdict.event_id),
        "decision_audit_id": str(verdict.decision_audit_id),
        "consumer_id": verdict.consumer_id,
        "reviewer": verdict.reviewer,
        "decided_at": _utc(verdict.decided_at),
        "agent_recommendation": (
            verdict.agent_recommendation.value if verdict.agent_recommendation else None
        ),
        "late": verdict.late,
        "label_verdict": verdict.verdict.value,
    }


def cost_row(event: CostEvent, audit_sequence: int) -> dict[str, Any]:
    return {
        "audit_sequence": audit_sequence,
        "cost_event_id": str(event.cost_event_id),
        "consumer_id": event.context.consumer_id,
        "cost_center": event.context.cost_center,
        "business_unit": event.context.business_unit,
        "use_case": event.context.use_case.value,
        "category": event.category.value,
        "item": event.item,
        "provider": event.provider,
        "quantity": event.quantity,
        "unit_cost_brl": event.unit_cost_brl,
        "cost_brl": event.cost_brl,
        "price_version": event.price_version,
        "triggered_by_event_id": str(event.triggered_by_event_id),
        "occurred_at": _utc(event.timestamp),
        "over_budget": event.over_budget,
    }


def _cost_ids(entry: AuditEntry) -> list[UUID]:
    ids = entry.payload.get("cost_event_ids")
    return [UUID(str(i)) for i in ids] if isinstance(ids, list) else []


@dataclass
class LakeExporter:
    audit: AuditLog
    costs: CostLedger
    sink: LakeSink
    #: Audit entries per chunk (one set of files and one commit per chunk).
    batch_size: int = 10_000

    async def export(self) -> ExportResult:
        discarded = self.sink.discard_uncommitted()
        cursor = self.sink.cursor()
        if cursor is not None:
            stored = await self.audit.read(from_sequence=cursor.sequence, limit=1)
            if not stored or stored[0].sequence != cursor.sequence or stored[0].hash != cursor.hash:
                msg = (
                    f"the lake was exported up to audit sequence {cursor.sequence}, which the "
                    "database no longer holds with the same hash (database reset?): "
                    "export to a new lake directory"
                )
                raise LakeDivergedError(msg)
        before = cursor.sequence if cursor else None
        after = before
        previous = cursor.hash if cursor else GENESIS_HASH
        totals: Counter[str] = Counter()
        while True:
            start = (after or 0) + 1
            entries = await self.audit.read(from_sequence=start, limit=self.batch_size)
            if not entries:
                break
            if not verify_segment(entries, first_sequence=start, hash_prev=previous):
                msg = f"the audit chain does not verify between sequences {start} and "
                msg += f"{entries[-1].sequence}; nothing after {after or 0} was exported"
                raise LakeDivergedError(msg)
            chunk = await self._chunk(entries)
            self.sink.write(chunk)
            totals.update({name: len(rows) for name, rows in chunk.tables.items()})
            after, previous = chunk.last_sequence, chunk.last_hash
        return ExportResult(
            before=before,
            after=after,
            rows={name: totals.get(name, 0) for name in EXPORT_TABLES},
            discarded_files=discarded,
        )

    async def _chunk(self, entries: Sequence[AuditEntry]) -> ExportChunk:
        decisions: list[dict[str, Any]] = []
        attempts: list[dict[str, Any]] = []
        calls: list[dict[str, Any]] = []
        verdicts: list[dict[str, Any]] = []
        cost_owner: dict[UUID, int] = {}
        for entry in entries:
            if entry.type == DECISION:
                decisions.append(decision_row(entry))
            elif entry.type in CHALLENGE_TYPES:
                attempts.extend(attempt_rows(entry))
            elif entry.type == REVIEW_VERDICT:
                verdicts.append(verdict_row(entry))
            calls.extend(provider_call_rows(entry))
            for cost_id in _cost_ids(entry):
                cost_owner.setdefault(cost_id, entry.sequence)
        found = await self.costs.by_ids(list(cost_owner))
        if len(found) != len(cost_owner):
            missing = len(cost_owner) - len(found)
            msg = f"{missing} cost events referenced by the audit trail are missing"
            raise LakeDivergedError(msg)
        costs = sorted(
            (cost_row(event, cost_owner[event.cost_event_id]) for event in found),
            key=lambda row: (row["audit_sequence"], row["cost_event_id"]),
        )
        return ExportChunk(
            first_sequence=entries[0].sequence,
            last_sequence=entries[-1].sequence,
            last_hash=entries[-1].hash,
            tables={
                DECISIONS: decisions,
                COST_EVENTS: costs,
                FACTOR_ATTEMPTS: attempts,
                REVIEW_VERDICTS: verdicts,
                PROVIDER_CALLS: calls,
                AUDIT_EVENTS: [audit_row(e) for e in entries],
            },
        )
