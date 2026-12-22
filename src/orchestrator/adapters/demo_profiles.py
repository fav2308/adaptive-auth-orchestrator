"""SYNTHETIC demo profiles and scenarios for the inspection page (no real data).

Pinned device and subject ids make the simulators return risky signals or fail, so every
branch of the decision core can be shown without crafting provider responses by hand.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel, ConfigDict

from orchestrator.domain.factor_results import FaceBureauMatch
from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus
from orchestrator.domain.sim_check import SimSignal

DEMO_DEVICES: Mapping[str, DeviceSignals] = MappingProxyType(
    {
        "dev-demo-emulator": DeviceSignals(
            device_id="dev-demo-emulator", trust_score=0.8, device_age_days=200, is_emulator=True
        ),
        "dev-demo-emulator-rooted": DeviceSignals(
            device_id="dev-demo-emulator-rooted",
            trust_score=0.4,
            device_age_days=1,
            is_emulator=True,
            is_rooted=True,
        ),
        "dev-demo-new-elsewhere": DeviceSignals(
            device_id="dev-demo-new-elsewhere",
            trust_score=0.9,
            device_age_days=1,
            location_mismatch=True,
        ),
    }
)

#: The bank app's devices (ADR-0052): ``bank-dev-`` + 16 hex of an HMAC of the install id.
#: Pinned to one clean profile so a demo device never comes out risky by the hash of its id;
#: only a demo scenario's directive (``travel``) or a real signal changes the decision.
BANK_DEVICE_PREFIX = "bank-dev-"
BANK_DEVICE_PROFILES: Mapping[str, DeviceSignals] = MappingProxyType(
    {
        BANK_DEVICE_PREFIX: DeviceSignals(
            device_id=f"{BANK_DEVICE_PREFIX}profile", trust_score=0.92, device_age_days=400
        )
    }
)
#: The bank app's customers (``bank-cust-<n>``): the carrier reports no recent SIM change
#: unless the ``sim_swap`` scenario's directive says so.
BANK_SUBJECT_PREFIX = "bank-cust-"
BANK_SIM_PROFILES: Mapping[str, SimSignal] = MappingProxyType({BANK_SUBJECT_PREFIX: SimSignal()})
#: Seeded customer 5 of the bank opened the account 10 days ago (new-account Pix limit,
#: ADR-0028), with a face checked by the bureau at onboarding (ADR-0032).
BANK_NEW_ACCOUNT_SUBJECT = "bank-cust-5"
#: Customers the bank opens through onboarding (its SYNTHETIC identity pool, numbers 101 to
#: 120): no face is enrolled until their bureau selfie passes (ADR-0031, ADR-0052 §1).
BANK_ONBOARDING_SUBJECTS: frozenset[str] = frozenset(
    f"{BANK_SUBJECT_PREFIX}{n}" for n in range(101, 121)
)

DEMO_SUBJECTS: Mapping[str, BureauSignals] = MappingProxyType(
    {
        "subj-demo-fraud-flag": BureauSignals(
            kyc_status=KycStatus.VERIFIED, fraud_flags=1, account_age_days=800
        ),
        "subj-demo-kyc-rejected": BureauSignals(
            kyc_status=KycStatus.REJECTED, fraud_flags=2, account_age_days=10
        ),
        # Account opened 5 days ago: its Pix fall under the new-account limit (ADR-0028).
        "subj-demo-new-account": BureauSignals(
            kyc_status=KycStatus.VERIFIED, fraud_flags=0, account_age_days=5
        ),
        BANK_NEW_ACCOUNT_SUBJECT: BureauSignals(
            kyc_status=KycStatus.VERIFIED, fraud_flags=0, account_age_days=10
        ),
    }
)

#: Keys for which the simulated provider is always down.
DEMO_FAILING_DEVICES: frozenset[str] = frozenset({"dev-demo-offline"})
DEMO_FAILING_SUBJECTS: frozenset[str] = frozenset({"subj-demo-bureau-offline"})
#: The carrier reports a SIM swap yesterday for this subject (ADR-0026).
DEMO_SIM_SWAPS: Mapping[str, SimSignal] = MappingProxyType(
    {"subj-demo-sim-swap": SimSignal(days_since_change=1)}
)
#: No face enrolled: a profile change goes to manual review (ADR-0027), or to the bureau
#: selfie where the policy offers it (ADR-0031).
DEMO_NO_FACE_SUBJECTS: frozenset[str] = frozenset({"subj-demo-no-face"}) | BANK_ONBOARDING_SUBJECTS
#: Onboarded after the face bureau joined: the enrolled face was checked (ADR-0031).
DEMO_BUREAU_CHECKED_SUBJECTS: Mapping[str, datetime] = MappingProxyType(
    {
        "subj-demo-bureau-checked": datetime(2026, 12, 17, 9, 0, tzinfo=UTC),
        BANK_NEW_ACCOUNT_SUBJECT: datetime(2026, 12, 18, 9, 0, tzinfo=UTC),
    }
)


#: SYNTHETIC demo API keys, public on purpose: accepted only in memory mode or, once loaded
#: with ``python -m orchestrator.cli apikeys seed-demo``, with AAO_ENVIRONMENT=local.
#: Never load them anywhere else.
DEMO_API_KEYS: Mapping[str, str] = MappingProxyType(
    {
        "cards-app": "aao_democards_demo-cards-app-synthetic-not-secret",
        "pix-app": "aao_demopix0_demo-pix-app-synthetic-not-secret-00",
        "registry-app": "aao_demoregs_demo-registry-app-synthetic-not-secret",
        # The bank backend of the simulated bank app (ADR-0052), as BANK_AAO_API_KEY.
        "bank-app": "aao_demobank0_demo-bank-app-synthetic-not-secret-000",
    }
)


#: Public SYNTHETIC operator keys for the local dashboard (ADR-0038): one per role. Loaded in
#: memory mode, or with ``python -m orchestrator.cli operators seed-demo`` and
#: AAO_ENVIRONMENT=local. Never load them anywhere else.
DEMO_OPERATOR_KEYS: Mapping[str, tuple[str, str]] = MappingProxyType(
    {
        "analyst-demo": ("analyst", "aaop_demoanalyst_demo-analyst-synthetic-not-secret-000"),
        "finops-demo": ("finops", "aaop_demofinops_demo-finops-synthetic-not-secret-0000"),
    }
)


class Scenario(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    expectation: str
    body: dict[str, Any]
    #: SYNTHETIC demo key of the scenario's consumer (the page sends it as Bearer).
    api_key: str


_CONSUMERS: dict[str, dict[str, str]] = {
    "cards-app": {"consumer_id": "cards-app", "cost_center": "CC-4120", "business_unit": "cards"},
    "pix-app": {"consumer_id": "pix-app", "cost_center": "CC-3300", "business_unit": "payments"},
    "registry-app": {
        "consumer_id": "registry-app",
        "cost_center": "CC-2210",
        "business_unit": "registry",
    },
}


def _scenario(
    sid: str,
    title: str,
    expectation: str,
    *,
    consumer: str,
    use_case: str,
    device: str = "dev-demo-trusted",
    subject: str = "subj-demo-regular",
    value: Decimal | None = None,
) -> Scenario:
    body: dict[str, Any] = {
        **_CONSUMERS[consumer],
        "use_case": use_case,
        "channel": "app",
        "subject_id": subject,
        "device_id": device,
    }
    if value is not None:
        body["value_brl"] = str(value)
    return Scenario(
        id=sid, title=title, expectation=expectation, body=body, api_key=DEMO_API_KEYS[consumer]
    )


#: Request bodies without ``event_id``/``timestamp``; the page adds fresh ones per run.
SCENARIOS: tuple[Scenario, ...] = (
    _scenario(
        "login-normal", "Login: cliente normal", "allow", consumer="cards-app", use_case="login"
    ),
    _scenario(
        "login-fraud-flag",
        "Login: 1 flag de fraude",
        "step_up senha",
        consumer="cards-app",
        use_case="login",
        subject="subj-demo-fraud-flag",
    ),
    _scenario(
        "login-emulator",
        "Login: emulador",
        "step_up WhatsApp",
        consumer="cards-app",
        use_case="login",
        device="dev-demo-emulator",
    ),
    _scenario(
        "login-kyc-rejected",
        "Login: KYC rejeitado",
        "deny",
        consumer="cards-app",
        use_case="login",
        subject="subj-demo-kyc-rejected",
    ),
    _scenario(
        "login-bureau-offline",
        "Login: bureau fora do ar",
        "step_up WhatsApp (degradado)",
        consumer="cards-app",
        use_case="login",
        subject="subj-demo-bureau-offline",
    ),
    _scenario(
        "pix-low",
        "Pix R$ 200: cliente normal",
        "step_up senha (piso LOW)",
        consumer="pix-app",
        use_case="pix",
        value=Decimal("200.00"),
    ),
    _scenario(
        "pix-high",
        "Pix R$ 3.000: cliente normal",
        "step_up WhatsApp",
        consumer="pix-app",
        use_case="pix",
        value=Decimal("3000.00"),
    ),
    _scenario(
        "pix-high-new-device",
        "Pix R$ 3.000: device novo em outro local",
        "step_up WhatsApp",
        consumer="pix-app",
        use_case="pix",
        device="dev-demo-new-elsewhere",
        value=Decimal("3000.00"),
    ),
    _scenario(
        "pix-high-emulator-rooted",
        "Pix R$ 3.000: emulador rooted",
        "deny",
        consumer="pix-app",
        use_case="pix",
        device="dev-demo-emulator-rooted",
        value=Decimal("3000.00"),
    ),
    _scenario(
        "pix-high-device-offline",
        "Pix R$ 3.000: device fora do ar",
        "deny (fail-safe)",
        consumer="pix-app",
        use_case="pix",
        device="dev-demo-offline",
        value=Decimal("3000.00"),
    ),
    _scenario(
        "credit-kyc-rejected",
        "Crédito: KYC rejeitado",
        "manual_review",
        consumer="cards-app",
        use_case="credit_request",
        subject="subj-demo-kyc-rejected",
    ),
    _scenario(
        "profile-change",
        "Mudança de cadastro: cliente normal",
        "step_up WhatsApp (piso SUBSTANTIAL)",
        consumer="registry-app",
        use_case="profile_change",
    ),
)

#: Biometric capture references with a pinned result (others follow the simulator's pass rate).
DEMO_BIOMETRIC_CAPTURES: Mapping[str, bool] = MappingProxyType(
    {"capture-demo-ok": True, "capture-demo-spoof": False}
)
#: SYNTHETIC face-bureau answers (ADR-0031): a selfie that matches, one that does not match the
#: document photo, and one whose face the bureau also holds under 3 other identities.
DEMO_BUREAU_CAPTURES: Mapping[str, FaceBureauMatch] = MappingProxyType(
    {
        "capture-demo-bureau-ok": FaceBureauMatch(
            matched=True, other_identities=0, provider_reference="fbu-demo"
        ),
        "capture-demo-bureau-mismatch": FaceBureauMatch(
            matched=False, other_identities=0, provider_reference="fbu-demo"
        ),
        "capture-demo-bureau-duplicate": FaceBureauMatch(
            matched=True, other_identities=3, provider_reference="fbu-demo"
        ),
    }
)
