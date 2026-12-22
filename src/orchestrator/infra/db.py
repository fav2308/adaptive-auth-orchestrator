"""Database schema (SQLAlchemy Core) and engine factory. Fact tables are append-only."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

metadata = MetaData()

#: Money is NUMERIC(12,4) BRL (docs/architecture/data-model.md).
_MONEY = Numeric(12, 4, asdecimal=True)

cost_event = Table(
    "cost_event",
    metadata,
    Column("cost_event_id", Uuid, primary_key=True),
    Column("consumer_id", String(64), nullable=False),
    Column("cost_center", String(64), nullable=False),
    Column("business_unit", String(64), nullable=False),
    Column("use_case", String(32), nullable=False),
    Column("category", String(16), nullable=False),
    Column("item", String(64), nullable=False),
    Column("provider", String(64), nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("unit_cost_brl", _MONEY, nullable=False),
    Column("cost_brl", _MONEY, nullable=False),
    Column("price_version", String(32), nullable=False),
    Column("triggered_by_event_id", Uuid, nullable=False),
    Column("timestamp", DateTime(timezone=True), nullable=False),
    Column("over_budget", Boolean, nullable=False, server_default="false"),
    Index("ix_cost_event_triggered_by", "triggered_by_event_id"),
    Index("ix_cost_event_cost_center_ts", "cost_center", "timestamp"),
    # Daily spend of the overview (migration 0018, ADR-0046).
    Index("ix_cost_event_ts", "timestamp"),
)

audit_event = Table(
    "audit_event",
    metadata,
    Column("sequence", BigInteger, primary_key=True, autoincrement=False),
    Column("audit_id", Uuid, nullable=False, unique=True),
    Column("type", String(64), nullable=False),
    Column("event_id", Uuid, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("timestamp", DateTime(timezone=True), nullable=False),
    Column("hash_prev", String(64), nullable=False),
    Column("hash", String(64), nullable=False, unique=True),
    Index("ix_audit_event_event_id", "event_id"),
    # Overview windows by type and time (migration 0018, ADR-0046).
    Index("ix_audit_event_type_ts", "type", "timestamp"),
    # Manual-review queue (migration 0012).
    Index(
        "ix_audit_event_manual_review",
        "sequence",
        postgresql_where=text(
            "type = 'decision' AND payload -> 'decision' ->> 'outcome' = 'manual_review'"
        ),
    ),
)

# Decisions by subject, for the review desk's case history (migration 0017, ADR-0044).
Index(
    "ix_audit_event_subject",
    audit_event.c.payload["event"]["subject_id"].astext,
    audit_event.c.sequence,
    postgresql_where=text("type = 'decision'"),
)

#: A step-up challenge: immutable once created; its state is derived from factor_attempt.
challenge = Table(
    "challenge",
    metadata,
    Column("challenge_id", Uuid, primary_key=True),
    # Not unique: each decision of an event may open its own challenge (migration 0008).
    Column("event_id", Uuid, nullable=False),
    Column("consumer_id", String(64), nullable=False),
    Column("cost_center", String(64), nullable=False),
    Column("business_unit", String(64), nullable=False),
    Column("use_case", String(32), nullable=False),
    Column("subject_id", String(64), nullable=False),
    Column("required_assurance", SmallInteger, nullable=False),
    Column("initial_factor", String(32), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("max_attempts", SmallInteger, nullable=False),
    Column("max_dispatches", SmallInteger, nullable=False),
    Index("ix_challenge_consumer_created", "consumer_id", "created_at"),
    Index("ix_challenge_event_id", "event_id"),
)

#: Append-only log of what happened in a challenge. Never the user's answer.
factor_attempt = Table(
    "factor_attempt",
    metadata,
    Column("challenge_id", Uuid, ForeignKey("challenge.challenge_id"), primary_key=True),
    Column("seq", Integer, primary_key=True, autoincrement=False),
    Column("kind", String(16), nullable=False),
    Column("factor", String(32), nullable=False),
    Column("result", String(32), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("provider_reference", String(64), nullable=True),
    # The provider call behind the attempt (ADR-0030); NULL on fallbacks and older rows.
    Column("provider", String(64), nullable=True),
    Column("provider_status", String(16), nullable=True),
    Column("latency_ms", Integer, nullable=True),
)

#: Append-only OTP suspension log: the latest event per subject is its state (ADR-0027).
otp_suspension_event = Table(
    "otp_suspension_event",
    metadata,
    Column("suspension_event_id", Uuid, primary_key=True),
    Column("subject_id", String(64), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("challenge_id", Uuid, ForeignKey("challenge.challenge_id"), nullable=True),
    Column("reviewer", String(64), nullable=True),
    Column("event_id", Uuid, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Index("ix_otp_suspension_subject", "subject_id", "occurred_at"),
)

#: Versioned price catalog. A new price is a new row with a later valid_from (ADR-0003).
price_entry = Table(
    "price_entry",
    metadata,
    Column("price_version", String(32), primary_key=True),
    Column("item", String(64), primary_key=True),
    Column("provider", String(64), primary_key=True),
    Column("unit_cost_brl", _MONEY, nullable=False),
    Column("valid_from", DateTime(timezone=True), nullable=False),
    Column("approved_by", String(64), nullable=False),
    Column("loaded_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("item", "provider", "valid_from", name="uq_price_entry_item_start"),
)

#: Versioned consumer registry: every change is a new version; the latest one is current.
consumer_version = Table(
    "consumer_version",
    metadata,
    Column("consumer_id", String(64), primary_key=True),
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("cost_center", String(64), nullable=False),
    Column("business_unit", String(64), nullable=False),
    Column("allowed_use_cases", JSONB, nullable=False),
    Column("monthly_budget_brl", _MONEY, nullable=False),
    Column("active", Boolean, nullable=False),
    Column("policy_overrides", JSONB, nullable=False),
    Column("approved_by", String(64), nullable=False),
    Column("loaded_at", DateTime(timezone=True), nullable=False),
    # SYNTHETIC demo consumer (ADR-0052, migration 0020); older rows read as false.
    Column("demo", Boolean, nullable=False, server_default=text("false")),
)

#: API keys: only the SHA-256 of the key is stored. Revocation is a separate append-only fact.
api_key = Table(
    "api_key",
    metadata,
    Column("key_id", String(16), primary_key=True),
    Column("consumer_id", String(64), nullable=False),
    Column("key_hash", String(64), nullable=False, unique=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("approved_by", String(64), nullable=False),
    Index("ix_api_key_consumer", "consumer_id"),
)

api_key_revocation = Table(
    "api_key_revocation",
    metadata,
    Column("key_id", String(16), ForeignKey("api_key.key_id"), primary_key=True),
    Column("revoked_at", DateTime(timezone=True), nullable=False),
    Column("revoked_by", String(64), nullable=False),
)

#: Operator keys (ADR-0038): people using the dashboard, with a role. Hash only, append-only.
operator_key = Table(
    "operator_key",
    metadata,
    Column("key_id", String(16), primary_key=True),
    Column("operator_id", String(64), nullable=False),
    Column("role", String(16), nullable=False),
    Column("key_hash", String(64), nullable=False, unique=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("approved_by", String(64), nullable=False),
    Index("ix_operator_key_operator", "operator_id"),
)

operator_key_revocation = Table(
    "operator_key_revocation",
    metadata,
    Column("key_id", String(16), ForeignKey("operator_key.key_id"), primary_key=True),
    Column("revoked_at", DateTime(timezone=True), nullable=False),
    Column("revoked_by", String(64), nullable=False),
)

#: Policy versions: content is immutable once registered (ADR: policy lifecycle).
policy_version = Table(
    "policy_version",
    metadata,
    Column("version", String(32), primary_key=True),
    Column("document", JSONB, nullable=False),
    Column("content_sha256", String(64), nullable=False),
    Column("registered_by", String(64), nullable=False),
    Column("registered_at", DateTime(timezone=True), nullable=False),
)

#: Status changes (draft/shadow/active/retired); the current status is the latest row.
policy_transition = Table(
    "policy_transition",
    metadata,
    Column("seq", BigInteger, primary_key=True, autoincrement=True),
    Column("version", String(32), ForeignKey("policy_version.version"), nullable=False),
    Column("from_status", String(16), nullable=True),
    Column("to_status", String(16), nullable=False),
    Column("approved_by", String(64), nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False),
)

#: Budget alerts: raised once per cost center, month and threshold (FR-10).
budget_alert = Table(
    "budget_alert",
    metadata,
    Column("alert_id", Uuid, primary_key=True),
    Column("cost_center", String(64), nullable=False),
    Column("period", String(7), nullable=False),
    Column("threshold_pct", SmallInteger, nullable=False),
    Column("budget_brl", _MONEY, nullable=False),
    Column("spent_brl", _MONEY, nullable=False),
    Column("triggered_by_event_id", Uuid, nullable=False),
    Column("raised_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("cost_center", "period", "threshold_pct", name="uq_budget_alert_once"),
)

#: Month-to-date spend of a cost center after each journal write; the latest row is current.
budget_spend = Table(
    "budget_spend",
    metadata,
    Column("seq", BigInteger, primary_key=True, autoincrement=True),
    Column("cost_center", String(64), nullable=False),
    Column("period", String(7), nullable=False),
    Column("spent_brl", _MONEY, nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Index("ix_budget_spend_latest", "cost_center", "period", "seq"),
)

#: A finished agent run, written once (ADR-0019). Masked data only; no prompt or answer text.
agent_run = Table(
    "agent_run",
    metadata,
    Column("run_id", Uuid, primary_key=True),
    Column("agent", String(64), nullable=False),
    Column("agent_version", String(32), nullable=False),
    Column("consumer_id", String(64), nullable=False),
    Column("cost_center", String(64), nullable=False),
    Column("business_unit", String(64), nullable=False),
    Column("use_case", String(32), nullable=False),
    Column("trigger", String(16), nullable=False),
    Column("requested_by", String(64), nullable=False),
    Column("subject_ref", String(128), nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=False),
    Column("status", String(16), nullable=False),
    Column("error", String(300), nullable=True),
    Column("budget", JSONB, nullable=False),
    Column("usage", JSONB, nullable=False),
    Column("cost_brl", _MONEY, nullable=False),
    Column("steps", JSONB, nullable=False),
    Index("ix_agent_run_agent_finished", "agent", "finished_at"),
    Index("ix_agent_run_finished", "finished_at"),
)

#: What an agent suggests; acting on it is a separate, human-approved fact (later steps).
agent_proposal = Table(
    "agent_proposal",
    metadata,
    Column("proposal_id", Uuid, primary_key=True),
    Column("run_id", Uuid, ForeignKey("agent_run.run_id"), nullable=False),
    Column("agent", String(64), nullable=False),
    Column("kind", String(64), nullable=False),
    Column("subject_ref", String(128), nullable=True),
    Column("summary", String(4000), nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_agent_proposal_run", "run_id"),
    Index("ix_agent_proposal_kind_created", "kind", "created_at"),
    Index("ix_agent_proposal_subject", "subject_ref", "kind", "created_at"),
)

#: A reviewer's verdict on a manual_review decision: one per decision, never changed (ADR-0021).
review_verdict = Table(
    "review_verdict",
    metadata,
    Column("verdict_id", Uuid, primary_key=True),
    Column("event_id", Uuid, nullable=False),
    Column("decision_audit_id", Uuid, nullable=False, unique=True),
    Column("consumer_id", String(64), nullable=False),
    Column("verdict", String(16), nullable=False),
    Column("reviewer", String(64), nullable=False),
    Column("notes", String(1000), nullable=True),
    Column("opinion_proposal_id", Uuid, ForeignKey("agent_proposal.proposal_id"), nullable=True),
    Column("agent_recommendation", String(16), nullable=True),
    Column("decided_at", DateTime(timezone=True), nullable=False),
    Column("late", Boolean, nullable=False, server_default=false()),
    Index("ix_review_verdict_event", "event_id"),
    Index("ix_review_verdict_decided_at", "decided_at"),
)

#: The CPF a consumer sent with a decision, sealed, found by its blind index (ADR-0051).
customer_identity = Table(
    "customer_identity",
    metadata,
    Column("event_id", Uuid, primary_key=True),
    Column("consumer_id", String(64), nullable=False),
    Column("subject_id", String(64), nullable=False),
    Column("cpf_index", String(64), nullable=False),
    Column("key_id", String(64), nullable=False),
    Column("cpf_sealed", LargeBinary, nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Index("ix_customer_identity_index", "cpf_index", "recorded_at"),
    Index("ix_customer_identity_subject", "consumer_id", "subject_id", "recorded_at"),
)

APPEND_ONLY_TABLES: tuple[str, ...] = (
    "cost_event",
    "audit_event",
    "challenge",
    "factor_attempt",
    "price_entry",
    "consumer_version",
    "api_key",
    "api_key_revocation",
    "operator_key",
    "operator_key_revocation",
    "policy_version",
    "policy_transition",
    "budget_alert",
    "budget_spend",
    "agent_run",
    "agent_proposal",
    "review_verdict",
    "otp_suspension_event",
    "customer_identity",
)


def async_url(url: str) -> str:
    """Use the asyncpg driver for a plain ``postgresql://`` URL."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url.removeprefix(prefix)
    return url


def create_engine(url: str) -> AsyncEngine:
    return create_async_engine(async_url(url), pool_pre_ping=True)
