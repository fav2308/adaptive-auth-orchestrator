import { PendingStore } from './pending';

describe('PendingStore', () => {
  it('holds the flow in memory and forgets the password', () => {
    const p = new PendingStore();
    p.setPassword('2468');
    expect(p.current).toBeNull();
    p.start({ handle: 'ana', firstName: 'Ana' });
    p.setPassword('2468');
    p.setFlowToken('flow');
    expect(p.current).toEqual({
      handle: 'ana',
      firstName: 'Ana',
      password: '2468',
      flowToken: 'flow',
    });
    p.forgetPassword();
    expect(p.current).toEqual({ handle: 'ana', firstName: 'Ana', password: null, flowToken: null });
    p.clear();
    p.setFlowToken('x');
    p.forgetPassword();
    expect(p.current).toBeNull();
  });
});
