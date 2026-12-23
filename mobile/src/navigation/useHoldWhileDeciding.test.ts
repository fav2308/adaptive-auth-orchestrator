import { renderHook } from '@testing-library/react-native';
import { BackHandler, Platform } from 'react-native';

import { useHoldWhileDeciding } from './useHoldWhileDeciding';

describe('useHoldWhileDeciding (ADR-0052 5.7 Q8)', () => {
  let handlers: (() => boolean)[];
  beforeEach(() => {
    handlers = [];
    jest.spyOn(BackHandler, 'addEventListener').mockImplementation((_e, h) => {
      handlers.push(h as () => boolean);
      return { remove: () => handlers.splice(handlers.indexOf(h as () => boolean), 1) };
    });
  });
  afterEach(() => jest.restoreAllMocks());

  it('turns the iOS swipe off while deciding and back on after', async () => {
    const navigation = { setOptions: jest.fn() };
    const { rerender } = await renderHook(
      ({ deciding }: { deciding: boolean }) => useHoldWhileDeciding(navigation, deciding),
      { initialProps: { deciding: false } },
    );
    expect(navigation.setOptions).toHaveBeenLastCalledWith({ gestureEnabled: true });
    await rerender({ deciding: true });
    expect(navigation.setOptions).toHaveBeenLastCalledWith({ gestureEnabled: false });
    await rerender({ deciding: false });
    expect(navigation.setOptions).toHaveBeenLastCalledWith({ gestureEnabled: true });
  });

  it('swallows Android back only while deciding', async () => {
    jest.replaceProperty(Platform, 'OS', 'android');
    const navigation = { setOptions: jest.fn() };
    const { rerender, unmount } = await renderHook(
      ({ deciding }: { deciding: boolean }) => useHoldWhileDeciding(navigation, deciding),
      { initialProps: { deciding: false } },
    );
    expect(handlers).toHaveLength(0);
    await rerender({ deciding: true });
    expect(handlers).toHaveLength(1);
    expect(handlers[0]!()).toBe(true);
    await rerender({ deciding: false });
    expect(handlers).toHaveLength(0);
    await rerender({ deciding: true });
    await unmount();
    expect(handlers).toHaveLength(0);
  });

  it('adds no Android listener on iOS', async () => {
    jest.replaceProperty(Platform, 'OS', 'ios');
    await renderHook(() => useHoldWhileDeciding({ setOptions: jest.fn() }, true));
    expect(handlers).toHaveLength(0);
  });
});
