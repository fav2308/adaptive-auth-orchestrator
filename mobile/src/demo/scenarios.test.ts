import { encodeGeohash } from '../signals/geohash';
import { MemoryStore, nodeCrypto } from '../test/fakes';
import { FAR_CELLS, farCell, SCENARIO_KEY, ScenarioStore } from './scenarios';

const CENTRES: Record<string, [number, number]> = {
  recife: [-8.0476, -34.877],
  porto_alegre: [-30.0346, -51.2177],
  manaus: [-3.119, -60.0217],
  brasilia: [-15.7939, -47.8828],
};

describe('demo scenarios', () => {
  it('far cells are the geohash of public city centres', () => {
    for (const cell of FAR_CELLS) {
      const [lat, lon] = CENTRES[cell.id]!;
      expect(encodeGeohash(lat, lon)).toBe(cell.geohash);
    }
    expect(farCell(undefined).id).toBe('recife');
  });

  it('activates one at a time, persists and turns off', async () => {
    const store = new MemoryStore();
    const s = await ScenarioStore.load(store, nodeCrypto.randomBytes);
    const seen = jest.fn();
    s.subscribe(seen);
    expect(s.current).toBeNull();
    await s.activate('travel', 'manaus');
    expect(s.current).toEqual({ id: 'travel', cell: 'manaus' });
    await s.activate('sim_swap');
    expect(s.current).toEqual({ id: 'sim_swap' });
    expect((await ScenarioStore.load(store, nodeCrypto.randomBytes)).current).toEqual({
      id: 'sim_swap',
    });
    await s.off();
    expect(await store.get(SCENARIO_KEY)).toBeNull();
    expect(seen).toHaveBeenCalledTimes(3);
  });

  it.each([
    ['not json', null],
    ['null', null],
    ['{"id":"heist"}', null],
    ['{"id":"new_wifi"}', null],
    ['{"id":"new_wifi","wifiHash":"XYZ"}', null],
    ['{"id":"travel","cell":"atlantis"}', { id: 'travel', cell: 'recife' }],
    ['{"id":"pix_burst"}', { id: 'pix_burst' }],
  ])('a stored %s loads as %j', async (raw, expected) => {
    const store = new MemoryStore();
    await store.set(SCENARIO_KEY, raw);
    expect((await ScenarioStore.load(store, nodeCrypto.randomBytes)).current).toEqual(expected);
  });
});
