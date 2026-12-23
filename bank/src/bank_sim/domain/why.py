"""Customer-safe "why" categories (design Q-A1, specified in step 5.3). Pure.

The app never receives reason codes or scores. When the orchestrator asks for more than an
``allow``, the bank maps its reason codes to one of seven categories, and the app shows one
plain sentence per category (copy keys ``common.why.<category>``).

``security_floor`` (ADR-0052 5.7, PM Q9) is the routine one: a step-up or deny whose only
reason is ``SECURITY_FLOOR_APPLIED`` (the normal assurance floor of the event type) gets a
neutral sentence instead of the protection-mode one. Any other code wins over it.

Strong fraud signals (emulator, root, bureau flags, KYC) are never named to the customer:
they would teach an attacker and accuse a legitimate person, so they fall into
``protection_mode``, like degraded providers and any code this table does not know.

When several codes apply, the first category in ``PRIORITY`` wins: a degraded provider
first (it changes what the customer can do next), then a recent change to the line or the
profile (it explains a switched factor), the new-account rule, the device, the place and the
value.
"""

from collections.abc import Iterable, Mapping
from enum import StrEnum
from types import MappingProxyType


class WhyCategory(StrEnum):
    NEW_DEVICE = "new_device"
    NEW_PLACE = "new_place"
    HIGH_VALUE = "high_value"
    RECENT_CHANGE = "recent_change"
    NEW_ACCOUNT = "new_account"
    PROTECTION_MODE = "protection_mode"
    SECURITY_FLOOR = "security_floor"


#: The normal floor of an event type; alone, it maps to ``security_floor``.
FLOOR_APPLIED = "SECURITY_FLOOR_APPLIED"


#: Degraded or unavailable signals: never named, always "a checagem a mais por precaução".
_DEGRADED = frozenset(
    {
        "DEGRADED_SIGNALS",
        "DEVICE_SIGNAL_UNAVAILABLE",
        "BUREAU_SIGNAL_UNAVAILABLE",
        "SIM_CHECK_UNAVAILABLE",
        "NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE",
        "FEATURES_UNAVAILABLE",
        "BEHAVIOR_BASELINE_UNAVAILABLE",
        "CHALLENGE_FACTOR_UNAVAILABLE",
    }
)

#: Strong fraud signals and a floor that denies or blocks: never named, and they outrank the
#: other categories (QA 5.3 m3). ``SECURITY_FLOOR_APPLIED`` is not here: it is the normal
#: assurance floor of an event type (every binding, a high-value Pix), so the other codes
#: explain it better.
_PROTECTION = frozenset(
    {
        "FRAUD_FLAGS",
        "DEVICE_EMULATOR",
        "DEVICE_ROOTED",
        "APP_DEVICE_EMULATOR",
        "APP_DEVICE_ROOTED",
        "SECURITY_FLOOR_DENY",
        "SECURITY_FLOOR_BLOCK",
    }
)

CODES: Mapping[WhyCategory, frozenset[str]] = MappingProxyType(
    {
        WhyCategory.PROTECTION_MODE: _DEGRADED | _PROTECTION,
        WhyCategory.RECENT_CHANGE: frozenset(
            {
                "SIM_CHANGED_RECENTLY",
                "OTP_SUSPENDED_FACE_REQUIRED",
                "OTP_SUSPENDED_BY_FACE_FAILURE",
                "PROFILE_CHANGES_7D",
            }
        ),
        WhyCategory.NEW_ACCOUNT: frozenset({"ACCOUNT_NEW", "NEW_ACCOUNT_PIX_LIMIT"}),
        WhyCategory.NEW_DEVICE: frozenset({"DEVICE_NEW", "DEVICE_NO_HISTORY", "NEW_DEVICES_7D"}),
        WhyCategory.NEW_PLACE: frozenset({"LOCATION_MISMATCH", "WIFI_NEW_NETWORK"}),
        WhyCategory.HIGH_VALUE: frozenset(
            {"HIGH_VALUE", "HIGH_VALUE_TRANSACTION", "PIX_ABOVE_P95"}
        ),
    }
)

#: Order of the checks; the first category with a matching code wins.
PRIORITY: tuple[WhyCategory, ...] = (
    WhyCategory.PROTECTION_MODE,
    WhyCategory.RECENT_CHANGE,
    WhyCategory.NEW_ACCOUNT,
    WhyCategory.NEW_DEVICE,
    WhyCategory.NEW_PLACE,
    WhyCategory.HIGH_VALUE,
)


def why_category(reason_codes: Iterable[str], *, binding: bool = False) -> WhyCategory:
    """The one category the customer sees for a step-up, a deny or a review.

    ``binding``: the action binds a new install (login on a new phone), so the category is
    ``new_device`` unless a degraded signal or a recent change says more. A binding always
    has the floor applied, so a floor-only binding stays ``new_device``.
    """
    codes = frozenset(reason_codes)
    if codes == {FLOOR_APPLIED} and not binding:
        return WhyCategory.SECURITY_FLOOR
    for category in PRIORITY:
        if codes & CODES[category]:
            if binding and category not in (
                WhyCategory.PROTECTION_MODE,
                WhyCategory.RECENT_CHANGE,
            ):
                return WhyCategory.NEW_DEVICE
            return category
    return WhyCategory.NEW_DEVICE if binding else WhyCategory.PROTECTION_MODE


class SwitchReason(StrEnum):
    """Why a challenge switched factor (design CHL-05), without reason codes."""

    SEND_FAILED = "send_failed"
    SIM = "sim"
    OTP_SUSPENDED = "otp_suspended"


_SWITCH: Mapping[str, SwitchReason] = MappingProxyType(
    {
        "CHALLENGE_FACTOR_UNAVAILABLE": SwitchReason.SEND_FAILED,
        "SIM_CHANGED_RECENTLY": SwitchReason.SIM,
        "SIM_CHECK_UNAVAILABLE": SwitchReason.SIM,
        "OTP_SUSPENDED_FACE_REQUIRED": SwitchReason.OTP_SUSPENDED,
    }
)


def switch_reason(reason_codes: Iterable[str]) -> SwitchReason | None:
    """The CHL-05 line for a challenge's codes, or ``None``; the codes never leave the bank."""
    for code in reason_codes:
        if code in _SWITCH:
            return _SWITCH[code]
    return None
