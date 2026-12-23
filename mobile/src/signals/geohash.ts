/**
 * Geohash encoding, on the phone (ADR-0052 §2). Precision 5 is a cell of about 4.9 × 4.9 km;
 * only that string leaves the phone. The coordinates it is computed from are never sent,
 * stored or logged: `encodeGeohash` is the only place they are read.
 */
export const GEOHASH_ALPHABET = '0123456789bcdefghjkmnpqrstuvwxyz';
export const GEOHASH_PRECISION = 5;
export const GEOHASH_PATTERN = /^[0-9bcdefghjkmnpqrstuvwxyz]{5}$/;

export function encodeGeohash(
  latitude: number,
  longitude: number,
  precision: number = GEOHASH_PRECISION,
): string | null {
  if (
    !Number.isFinite(latitude) ||
    !Number.isFinite(longitude) ||
    latitude < -90 ||
    latitude > 90 ||
    longitude < -180 ||
    longitude > 180 ||
    !Number.isInteger(precision) ||
    precision < 1 ||
    precision > 12
  ) {
    return null;
  }
  let latLo = -90;
  let latHi = 90;
  let lonLo = -180;
  let lonHi = 180;
  let even = true; // bits alternate, starting with longitude
  let bit = 0;
  let value = 0;
  let hash = '';
  while (hash.length < precision) {
    if (even) {
      const mid = (lonLo + lonHi) / 2;
      if (longitude >= mid) {
        value = value * 2 + 1;
        lonLo = mid;
      } else {
        value *= 2;
        lonHi = mid;
      }
    } else {
      const mid = (latLo + latHi) / 2;
      if (latitude >= mid) {
        value = value * 2 + 1;
        latLo = mid;
      } else {
        value *= 2;
        latHi = mid;
      }
    }
    even = !even;
    bit += 1;
    if (bit === 5) {
      hash += GEOHASH_ALPHABET[value];
      bit = 0;
      value = 0;
    }
  }
  return hash;
}
