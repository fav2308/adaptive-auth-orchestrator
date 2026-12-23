/**
 * Pix key detection on the phone (components.md §2.3 `PixKeyInput`). The key is read as typed
 * and normalised to the form the bank accepts: a CPF of 11 digits, a +55 phone, an e-mail or a
 * random key (UUID). The bank answers the same synthetic recipient for any valid key; it has
 * no CNPJ keys, so a 14-digit key is recognised (to say so) but never looked up.
 */
export type DetectedKeyType = 'cpf' | 'cnpj' | 'phone' | 'email' | 'random';

export type KeyCheck =
  | { kind: 'empty' }
  | { kind: 'typing'; type: DetectedKeyType | null }
  | { kind: 'valid'; type: DetectedKeyType; normalized: string }
  | { kind: 'invalid'; type: DetectedKeyType };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const EMAIL = /^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}$/;
const PHONE_SHAPE = /^\+?[\d\s().-]+$/;

/** CPF check digits (the bank refuses a CPF key with wrong ones). */
export function isValidCpf(digits: string): boolean {
  if (!/^\d{11}$/.test(digits) || /^(\d)\1{10}$/.test(digits)) return false;
  const check = (len: number) => {
    let sum = 0;
    for (let i = 0; i < len; i++) sum += Number(digits[i]) * (len + 1 - i);
    const rest = (sum * 10) % 11;
    return rest === 10 ? 0 : rest;
  };
  return check(9) === Number(digits[9]) && check(10) === Number(digits[10]);
}

/** Phone digits as +55 + area code + number, or null. */
function phoneOf(raw: string): string | null {
  let digits = raw.replace(/\D/g, '');
  if (raw.trim().startsWith('+')) {
    if (!digits.startsWith('55')) return null;
    digits = digits.slice(2);
  }
  return digits.length === 10 || digits.length === 11 ? `+55${digits}` : null;
}

export function checkKey(input: string): KeyCheck {
  const raw = input.trim();
  if (raw === '') return { kind: 'empty' };
  if (raw.includes('@')) {
    return EMAIL.test(raw)
      ? { kind: 'valid', type: 'email', normalized: raw }
      : { kind: 'typing', type: 'email' };
  }
  if (UUID.test(raw)) return { kind: 'valid', type: 'random', normalized: raw.toLowerCase() };
  if (/[a-f]/i.test(raw) && /^[0-9a-f-]+$/i.test(raw)) return { kind: 'typing', type: 'random' };
  if (!PHONE_SHAPE.test(raw)) return { kind: 'typing', type: null };

  const digits = raw.replace(/\D/g, '');
  const phoneLike = raw.startsWith('+') || raw.includes('(');
  if (!phoneLike && digits.length === 11 && isValidCpf(digits)) {
    return { kind: 'valid', type: 'cpf', normalized: digits };
  }
  if (!phoneLike && /^\d{3}\.\d{3}\.\d{3}-\d{2}$/.test(raw)) {
    return isValidCpf(digits)
      ? { kind: 'valid', type: 'cpf', normalized: digits }
      : { kind: 'invalid', type: 'cpf' };
  }
  if (!phoneLike && digits.length === 14)
    return { kind: 'valid', type: 'cnpj', normalized: digits };
  const phone = phoneOf(raw);
  if (phone) return { kind: 'valid', type: 'phone', normalized: phone };
  if (phoneLike) return { kind: 'typing', type: 'phone' };
  return { kind: 'typing', type: digits.length > 11 ? 'cnpj' : 'cpf' };
}

/**
 * What "Continuar" says about a key that is not valid yet: the type's format hint, once the
 * person tries to continue (never while typing).
 */
export function invalidTypeOf(check: KeyCheck): DetectedKeyType {
  if (check.kind === 'invalid' || check.kind === 'typing') return check.type ?? 'cpf';
  return 'cpf';
}
