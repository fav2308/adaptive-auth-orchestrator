/**
 * The CPF as typed in the palette (ADR-0051). Pure, so the browser can mask while the analyst
 * types; the check digits are verified by the API, which also audits the search.
 */

const CPF_DIGITS = 11;
const CPF_SHAPE = /^[\d.\-\s]+$/;

/** The digits of a text written only with digits, dots, dashes and spaces; else null. */
export function cpfDigits(text: string): string | null {
  const trimmed = text.trim();
  if (!CPF_SHAPE.test(trimmed)) return null;
  const digits = trimmed.replace(/\D/g, "");
  return digits.length > 0 ? digits : null;
}

/** A complete CPF (eleven digits, with or without its punctuation)? */
export function isCpfQuery(text: string): boolean {
  return cpfDigits(text)?.length === CPF_DIGITS;
}

/**
 * Up to eleven typed digits, shown as 000.000.000-00 as far as they go. Anything else (a case
 * id with letters, a pasted UUID, a consumer name) is left exactly as typed.
 */
export function maskCpfInput(text: string): string {
  const digits = cpfDigits(text);
  if (digits === null || digits.length > CPF_DIGITS) return text;
  const parts = [digits.slice(0, 3), digits.slice(3, 6), digits.slice(6, 9)].filter(Boolean);
  const check = digits.slice(9);
  return parts.join(".") + (check ? `-${check}` : "");
}
