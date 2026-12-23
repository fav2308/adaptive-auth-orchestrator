import { base64UrlEncode } from '../device/encoding';
import { MemoryStore, nodeCrypto } from '../test/fakes';
import { LastSent } from './lastSent';
import { loadOrCreateSalt, SIGNAL_KEYS, SignalSettings } from './settings';

describe('signal settings', () => {
  it('defaults: no consent, every signal on, no explainer shown', async () => {
    const s = await SignalSettings.load(new MemoryStore());
    expect(s.current).toEqual({
      consent: false,
      prefs: { geo: true, wifi: true, rhythm: true },
      explained: { location: false, rhythm: false },
    });
    expect(s.pendingExplainer()).toBe('location');
  });

  it('persists choices and notifies', async () => {
    const store = new MemoryStore();
    const s = await SignalSettings.load(store);
    const seen = jest.fn();
    const off = s.subscribe(seen);
    await s.acceptConsent();
    await s.setPref('geo', false);
    await s.markExplained('location');
    expect(s.pendingExplainer()).toBe('rhythm');
    await s.markExplained('rhythm');
    expect(s.pendingExplainer()).toBeNull();
    off();
    await s.setPref('rhythm', false);
    expect(seen).toHaveBeenCalledTimes(4);
    const again = await SignalSettings.load(store);
    expect(again.current).toEqual({
      consent: true,
      prefs: { geo: false, wifi: true, rhythm: false },
      explained: { location: true, rhythm: true },
    });
    expect(again.prefs.geo).toBe(false);
  });

  it('the salt: 32 bytes per install, reused, a corrupt one replaced', async () => {
    const store = new MemoryStore();
    const a = await loadOrCreateSalt(store, nodeCrypto.randomBytes);
    expect(a).toHaveLength(32);
    expect(await loadOrCreateSalt(store, nodeCrypto.randomBytes)).toEqual(a);
    await store.set(SIGNAL_KEYS.wifiSalt, '!!');
    const b = await loadOrCreateSalt(store, nodeCrypto.randomBytes);
    expect(b).not.toEqual(a);
    await store.set(SIGNAL_KEYS.wifiSalt, base64UrlEncode(new Uint8Array(8)));
    expect(await loadOrCreateSalt(store, nodeCrypto.randomBytes)).toHaveLength(32);
  });

  it('the last payload lives in memory and notifies', () => {
    const last = new LastSent();
    const seen = jest.fn();
    const off = last.subscribe(seen);
    last.set(null);
    off();
    last.set(null);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(last.current).toBeNull();
  });
});
