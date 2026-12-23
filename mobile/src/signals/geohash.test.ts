import { encodeGeohash, GEOHASH_PATTERN } from './geohash';

describe('geohash (encoded on the phone)', () => {
  it.each([
    // Known vectors (geohash.org / Wikipedia).
    [57.64911, 10.40744, 11, 'u4pruydqqvj'],
    [42.6, -5.6, 5, 'ezs42'],
    [57.64911, 10.40744, 5, 'u4pru'],
    // Precision 5 is the contract's cell (about 4.9 x 4.9 km).
    [-23.5505, -46.6333, 5, '6gyf4'],
    [0, 0, 5, 's0000'],
    [-90, -180, 5, '00000'],
    [90, 180, 5, 'zzzzz'],
  ])('(%f, %f) at %i is %s', (lat, lon, precision, expected) => {
    expect(encodeGeohash(lat, lon, precision)).toBe(expected);
  });

  it('defaults to precision 5 in the contract alphabet', () => {
    const hash = encodeGeohash(-8.0476, -34.877);
    expect(hash).toBe('7nx4n');
    expect(hash).toMatch(GEOHASH_PATTERN);
  });

  it.each([
    [NaN, 0],
    [0, Infinity],
    [91, 0],
    [0, -181],
  ])('refuses an impossible coordinate (%f, %f)', (lat, lon) => {
    expect(encodeGeohash(lat, lon)).toBeNull();
  });

  it('refuses a silly precision', () => {
    expect(encodeGeohash(0, 0, 0)).toBeNull();
    expect(encodeGeohash(0, 0, 13)).toBeNull();
    expect(encodeGeohash(0, 0, 2.5)).toBeNull();
  });
});
