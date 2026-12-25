"""Decision explanations (Phase 3 step 8, ADR-0020). Internal audience only.

An explanation is built from the **recorded** decision, never from a new evaluation, and
must stay faithful to it: it explains every reason code of the decision and no other. The
glossary below is the deterministic ground truth the model paraphrases. The model sees no
subject or device id: they do not help explain and are not needed (data minimization).
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from orchestrator.domain.app_signals import marker_scenario
from orchestrator.domain.decision import Decision
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.primitives import FROZEN, ReasonCode
from orchestrator.domain.risk import RiskAssessment

#: What each reason code means, in the internal analysts' language (pt-BR).
REASON_GLOSSARY: dict[str, str] = {
    # Scorer (rules-v1)
    "DEVICE_SIGNAL_UNAVAILABLE": "O provedor de device fingerprint não respondeu a tempo.",
    "DEVICE_EMULATOR": "O dispositivo parece ser um emulador.",
    "DEVICE_ROOTED": "O dispositivo tem root ou jailbreak.",
    "DEVICE_LOW_TRUST": "O provedor deu baixa confiança ao dispositivo.",
    "DEVICE_NEW": "O dispositivo foi visto pela primeira vez há poucos dias.",
    "LOCATION_MISMATCH": "A localização do dispositivo não bate com a esperada.",
    "BUREAU_SIGNAL_UNAVAILABLE": "O bureau não respondeu a tempo.",
    "KYC_PENDING": "O cadastro (KYC) do cliente está pendente no bureau.",
    "KYC_REJECTED": "O cadastro (KYC) do cliente foi rejeitado no bureau.",
    "FRAUD_FLAGS": "O bureau tem marcações de fraude para o cliente.",
    "ACCOUNT_NEW": "A conta do cliente é recente.",
    "HIGH_VALUE": "O valor da operação está acima do limite de alto valor do score.",
    # Scorer v2 (shadow only; listed so a future promotion is already covered)
    "FEATURES_UNAVAILABLE": "O histórico comportamental não estava disponível.",
    "SUBJECT_NO_HISTORY": "O cliente não tem histórico recente.",
    "DEVICE_NO_HISTORY": "O dispositivo não tem histórico recente.",
    "MANY_DEVICES_30D": "O cliente usou muitos dispositivos nos últimos 30 dias.",
    "NEW_DEVICES_7D": "O cliente usou dispositivos novos nos últimos 7 dias.",
    "DEVICE_SHARED_30D": "O dispositivo foi usado por vários clientes nos últimos 30 dias.",
    "VELOCITY_24H": "Muitos eventos do cliente nas últimas 24 horas.",
    "PIX_FIRST_TIME": "Primeiro Pix do cliente no histórico.",
    "PIX_ABOVE_P95": "Pix acima do valor habitual do cliente (p95 de 90 dias).",
    "PIX_BURST_24H": "Muitos Pix do cliente nas últimas 24 horas.",
    "CREDIT_REQUESTS_7D": "Muitos pedidos de crédito do cliente nos últimos 7 dias.",
    "DEVICE_CREDIT_7D": "Muitos pedidos de crédito a partir do dispositivo em 7 dias.",
    "PROFILE_CHANGES_7D": "Muitas alterações cadastrais do cliente nos últimos 7 dias.",
    # Scorer v3 (shadow only): trust rule, reduces the score
    "HABITUAL_CONTEXT": (
        "Contexto habitual: dispositivo vinculado ao cliente, rede já usada e local de costume "
        "(reduz o score)."
    ),
    # Scorer v4 (shadow only): app signals (ADR-0052). Most come from the app's own report.
    "TYPING_CADENCE_ANOMALY": (
        "O ritmo de digitação medido pelo app está muito longe do habitual do cliente neste campo."
    ),
    "TYPING_PASTED_CREDENTIAL": "O app informa que a senha foi colada, não digitada.",
    "BEHAVIOR_NO_BASELINE": (
        "O cliente ainda não tem amostras suficientes de ritmo de digitação para comparar."
    ),
    "BEHAVIOR_BASELINE_UNAVAILABLE": (
        "O histórico de ritmo de digitação do cliente não respondeu ou não está disponível: "
        "o ritmo não foi comparado."
    ),
    "WIFI_NEW_NETWORK": (
        "O app informa uma rede Wi-Fi que o cliente não usou nos últimos 90 dias."
    ),
    "APP_DEVICE_EMULATOR": (
        "O próprio app informa que roda num emulador (autodeclarado; não substitui o provedor "
        "de dispositivo)."
    ),
    "APP_DEVICE_ROOTED": (
        "O próprio app informa que o aparelho tem root (autodeclarado; não substitui o "
        "provedor de dispositivo)."
    ),
    "PIX_VELOCITY_1H": "Muitos Pix do cliente na última hora (contagem do próprio orquestrador).",
    # Policy and factor selection
    "HIGH_VALUE_TRANSACTION": "A política exige mais garantia para operações de alto valor.",
    "DEGRADED_SIGNALS": "Sinais faltando: a política aplicou o modo seguro do caso de uso.",
    "CONSUMER_POLICY_APPLIED": "A política do consumidor endureceu a decisão.",
    "SECURITY_FLOOR_APPLIED": "O piso de segurança do caso de uso elevou a garantia exigida.",
    "SECURITY_FLOOR_BLOCK": "O piso de segurança bloqueou por um motivo grave.",
    "SECURITY_FLOOR_DENY": "O piso de segurança negou por score muito alto.",
    "NO_ELIGIBLE_FACTOR": "Nenhum fator disponível atinge a garantia exigida.",
    "SIM_CHANGED_RECENTLY": (
        "A operadora informa troca de chip recente: código por SMS ou WhatsApp não é usado."
    ),
    "SIM_CHECK_UNAVAILABLE": (
        "A operadora não respondeu sobre o chip: por segurança, código por SMS ou WhatsApp "
        "não é usado."
    ),
    "OTP_SUSPENDED_FACE_REQUIRED": (
        "O envio de códigos está suspenso para este cliente após falha na validação facial: "
        "para voltar a receber códigos, valide seu rosto."
    ),
    "FACE_NOT_ENROLLED": (
        "O cliente não tem face cadastrada para confirmar a alteração cadastral: "
        "a alteração vai para revisão manual."
    ),
    "OTP_SUSPENDED_BY_FACE_FAILURE": (
        "A validação facial falhou em todas as tentativas numa alteração cadastral: "
        "a alteração foi negada e o envio de códigos ficou suspenso."
    ),
    "OTP_RESTORED_BY_FACE": "A validação facial passou: o envio de códigos voltou a valer.",
    "FACE_INSTEAD_OF_REVIEW": (
        "O score pedia revisão manual, mas a face do cliente foi validada no bureau no "
        "cadastro: pede-se validação facial no lugar da revisão (falhou, vai para revisão)."
    ),
    "BUREAU_SELFIE_WITHOUT_FACE": (
        "O cliente não tem face cadastrada: pede-se uma selfie validada no bureau de faces "
        "no lugar da revisão manual (falhou, vai para revisão)."
    ),
    "NEW_ACCOUNT_FACE_INCONSISTENT": (
        "Conta aberta depois que o onboarding passou a exigir face validada no bureau, mas o "
        "cadastro de face não está assim (falha de onboarding ou fraude): sem face, vai para "
        "revisão manual, sem selfie; com face não validada, não troca a revisão por face."
    ),
    "PIX_REVIEW_EXPIRED": (
        "O Pix retido para revisão manual não recebeu veredito até o prazo: fica negado "
        "(um veredito que chegue depois é registrado, mas não libera o Pix)."
    ),
    "FACE_ENROLLED_BY_BUREAU": (
        "A selfie foi validada no bureau de faces e passou a ser a face cadastrada do cliente."
    ),
    "FACE_ENROLLMENT_FAILED": (
        "A selfie foi validada no bureau de faces, mas o cadastro da face falhou: "
        "a próxima alteração cadastral pede a selfie de novo."
    ),
    "NEW_ACCOUNT_PIX_LIMIT": (
        "Conta aberta há pouco tempo com Pix acima do limite das últimas 24 horas: "
        "o Pix fica em espera para revisão manual."
    ),
    "NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE": (
        "Conta aberta há pouco tempo e o total de Pix das últimas 24 horas não pôde ser lido: "
        "por segurança, o Pix fica em espera para revisão manual."
    ),
    "OTP_RESTORED_BY_ANALYST": ("Um analista liberou o envio de códigos após análise manual."),
}

_MAX_FACTORS = 32


class DecisionFacts(BaseModel):
    """What the explainer may know about one recorded decision. No subject or device id.

    ``app_scenario`` is the demo scenario id when the event came from the bank app's demo
    panel (ADR-0052 §3): a SYNTHETIC situation, so agents can say so and never treat it as a
    real case. The app signals themselves never enter the facts (ADR-0052 §7).
    """

    model_config = FROZEN

    decision_audit_id: UUID
    event_id: UUID
    decided_at: datetime
    use_case: str
    channel: str
    value_brl: str | None
    outcome: str
    required_assurance: str
    selected_factor: str | None
    reason_codes: tuple[ReasonCode, ...]
    glossary: dict[str, str]
    score: int
    confidence: float
    degraded: bool
    policy_version: str
    scorer_version: str
    device: dict[str, JsonValue] | None
    bureau: dict[str, JsonValue] | None
    app_scenario: str | None = None

    @classmethod
    def from_audit(
        cls, audit_id: UUID, timestamp: datetime, payload: dict[str, Any]
    ) -> "DecisionFacts":
        """Facts of a ``decision`` audit entry, read back through the domain models."""
        event = AuthEvent.model_validate(payload["event"])
        assessment = RiskAssessment.model_validate(payload["assessment"])
        decision = Decision.model_validate(payload["decision"])
        signals = assessment.signals_snapshot
        return cls(
            decision_audit_id=audit_id,
            event_id=event.event_id,
            decided_at=timestamp,
            use_case=event.context.use_case.value,
            channel=event.channel.value,
            value_brl=str(event.value_brl) if event.value_brl is not None else None,
            outcome=decision.outcome.value,
            required_assurance=decision.required_assurance.name.lower(),
            selected_factor=decision.selected_factor.value if decision.selected_factor else None,
            reason_codes=decision.reason_codes,
            glossary={
                code: REASON_GLOSSARY.get(code, "Código sem descrição no glossário.")
                for code in dict.fromkeys(decision.reason_codes)
            },
            score=assessment.score,
            confidence=assessment.confidence,
            degraded=signals.degraded,
            policy_version=decision.policy_version,
            scorer_version=assessment.scorer_version,
            device=(
                signals.device.model_dump(mode="json", exclude={"device_id"})
                if signals.device
                else None
            ),
            bureau=signals.bureau.model_dump(mode="json") if signals.bureau else None,
            app_scenario=marker_scenario(payload.get("app_signals")),
        )


class FactorExplanation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    reason_code: ReasonCode
    text: str = Field(min_length=1, max_length=400)


class Explanation(BaseModel):
    """The model's structured answer. Unknown keys are ignored, missing ones are errors."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    summary: str = Field(min_length=1, max_length=800)
    factors: tuple[FactorExplanation, ...] = Field(default=(), max_length=_MAX_FACTORS)
    next_step: str = Field(min_length=1, max_length=400)


def unfaithful(explanation: Explanation, facts: DecisionFacts) -> list[str]:
    """Why ``explanation`` is not faithful to the decision (empty when it is).

    Every reason code of the decision is explained exactly once and no other code appears.
    """
    cited = [f.reason_code for f in explanation.factors]
    expected = set(facts.reason_codes)
    problems = []
    invented = sorted(set(cited) - expected)
    missing = sorted(expected - set(cited))
    repeated = sorted({c for c in cited if cited.count(c) > 1})
    if invented:
        problems.append(f"codes not in the decision: {', '.join(invented)}")
    if missing:
        problems.append(f"codes not explained: {', '.join(missing)}")
    if repeated:
        problems.append(f"codes explained more than once: {', '.join(repeated)}")
    return problems
