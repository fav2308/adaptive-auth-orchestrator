import type { Locale } from "./messages";

/**
 * US English of the platform's reason-code glossary. The reference is the API's pt-BR glossary
 * (`REASON_GLOSSARY`, ADR-0020): pt-BR shows the API's text as is, en-US shows this
 * translation. `tests/unit/test_web_glossary.py` fails if a code exists on one side only.
 */
export const REASON_CODES_EN_US: Record<string, string> = {
  // Scorer (rules-v1)
  DEVICE_SIGNAL_UNAVAILABLE: "The device fingerprint provider did not answer in time.",
  DEVICE_EMULATOR: "The device looks like an emulator.",
  DEVICE_ROOTED: "The device is rooted or jailbroken.",
  DEVICE_LOW_TRUST: "The provider gave the device low trust.",
  DEVICE_NEW: "The device was first seen a few days ago.",
  LOCATION_MISMATCH: "The device's location does not match the expected one.",
  BUREAU_SIGNAL_UNAVAILABLE: "The bureau did not answer in time.",
  KYC_PENDING: "The customer's registration (KYC) is pending at the bureau.",
  KYC_REJECTED: "The customer's registration (KYC) was rejected at the bureau.",
  FRAUD_FLAGS: "The bureau has fraud flags for the customer.",
  ACCOUNT_NEW: "The customer's account is recent.",
  HIGH_VALUE: "The amount is above the score's high-value limit.",
  // Scorer v2 (shadow only)
  FEATURES_UNAVAILABLE: "The behavioral history was not available.",
  SUBJECT_NO_HISTORY: "The customer has no recent history.",
  DEVICE_NO_HISTORY: "The device has no recent history.",
  MANY_DEVICES_30D: "The customer used many devices in the last 30 days.",
  NEW_DEVICES_7D: "The customer used new devices in the last 7 days.",
  DEVICE_SHARED_30D: "The device was used by several customers in the last 30 days.",
  VELOCITY_24H: "Many events from the customer in the last 24 hours.",
  PIX_FIRST_TIME: "The customer's first Pix in the history.",
  PIX_ABOVE_P95: "Pix above the customer's usual amount (90-day p95).",
  PIX_BURST_24H: "Many Pix from the customer in the last 24 hours.",
  CREDIT_REQUESTS_7D: "Many credit requests from the customer in the last 7 days.",
  DEVICE_CREDIT_7D: "Many credit requests from the device in 7 days.",
  PROFILE_CHANGES_7D: "Many profile changes by the customer in the last 7 days.",
  // Scorer v3 (shadow only)
  HABITUAL_CONTEXT:
    "Habitual context: device bound to the customer, network already used and usual location (lowers the score).",
  // Scorer v4 (shadow only): app signals (ADR-0052). Most come from the app's own report.
  TYPING_CADENCE_ANOMALY: "The typing rhythm measured by the app is far from the customer's usual one for this field.",
  TYPING_PASTED_CREDENTIAL: "The app reports that the password was pasted, not typed.",
  BEHAVIOR_NO_BASELINE: "The customer does not have enough typing-rhythm samples to compare yet.",
  BEHAVIOR_BASELINE_UNAVAILABLE:
    "The customer's typing-rhythm history did not answer or is not available: the rhythm was not compared.",
  WIFI_NEW_NETWORK: "The app reports a Wi-Fi network the customer has not used in the last 90 days.",
  APP_DEVICE_EMULATOR:
    "The app itself reports running on an emulator (self-reported; it does not replace the device provider).",
  APP_DEVICE_ROOTED:
    "The app itself reports a rooted phone (self-reported; it does not replace the device provider).",
  PIX_VELOCITY_1H: "Many Pix from the customer in the last hour (the orchestrator's own count).",
  // Policy and factor selection
  HIGH_VALUE_TRANSACTION: "The policy requires more assurance for high-value operations.",
  DEGRADED_SIGNALS: "Signals missing: the policy applied the use case's safe mode.",
  CONSUMER_POLICY_APPLIED: "The consumer's policy made the decision stricter.",
  SECURITY_FLOOR_APPLIED: "The use case's security floor raised the required assurance.",
  SECURITY_FLOOR_BLOCK: "The security floor blocked for a serious reason.",
  SECURITY_FLOOR_DENY: "The security floor denied because of a very high score.",
  NO_ELIGIBLE_FACTOR: "No available factor reaches the required assurance.",
  SIM_CHANGED_RECENTLY: "The carrier reports a recent SIM change: codes by SMS or WhatsApp are not used.",
  SIM_CHECK_UNAVAILABLE:
    "The carrier did not answer about the SIM: for safety, codes by SMS or WhatsApp are not used.",
  OTP_SUSPENDED_FACE_REQUIRED:
    "Codes are suspended for this customer after a failed face check: to receive codes again, validate your face.",
  FACE_NOT_ENROLLED:
    "The customer has no enrolled face to confirm the profile change: the change goes to manual review.",
  OTP_SUSPENDED_BY_FACE_FAILURE:
    "The face check failed on every attempt in a profile change: the change was denied and codes were suspended.",
  OTP_RESTORED_BY_FACE: "The face check passed: codes are valid again.",
  FACE_INSTEAD_OF_REVIEW:
    "The score asked for manual review, but the customer's face was validated at the bureau at onboarding: a face check is asked instead of the review (if it fails, it goes to review).",
  BUREAU_SELFIE_WITHOUT_FACE:
    "The customer has no enrolled face: a selfie validated at the face bureau is asked instead of manual review (if it fails, it goes to review).",
  NEW_ACCOUNT_FACE_INCONSISTENT:
    "Account opened after onboarding started to require a bureau-validated face, but its face enrollment is not like that (onboarding failure or fraud): without a face, it goes to manual review, without a selfie; with a face not validated, review is not swapped for a face check.",
  PIX_REVIEW_EXPIRED:
    "The Pix held for manual review got no verdict before the deadline: it stays denied (a later verdict is recorded but does not release the Pix).",
  FACE_ENROLLED_BY_BUREAU:
    "The selfie was validated at the face bureau and became the customer's enrolled face.",
  FACE_ENROLLMENT_FAILED:
    "The selfie was validated at the face bureau, but the face enrollment failed: the next profile change asks for the selfie again.",
  NEW_ACCOUNT_PIX_LIMIT:
    "Recently opened account with Pix above its 24-hour limit: the Pix is held for manual review.",
  NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE:
    "Recently opened account and its Pix total for the last 24 hours could not be read: for safety, the Pix is held for manual review.",
  OTP_RESTORED_BY_ANALYST: "An analyst restored codes after a manual review.",
};

/** What a reason code means, in the reader's language; the API's text is the fallback. */
export function reasonText(code: string, locale: Locale, apiGlossary: Record<string, string>): string {
  if (locale === "en-US" && code in REASON_CODES_EN_US) return REASON_CODES_EN_US[code]!;
  return apiGlossary[code] ?? code;
}
