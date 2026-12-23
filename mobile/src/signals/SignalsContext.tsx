/**
 * React access to the signal services: the cadence capture of the two measured inputs
 * (components.md `captureCadence`), the touch capture of the app's screens and the settings.
 * Outside a provider (a screen rendered alone) every capture is a no-op.
 */
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { View } from 'react-native';

import type { DeviceSignalsBuilder } from './builder';
import { CadenceRecorder, type TypedField, type TypingRegistry } from './cadence';
import type { LastSent } from './lastSent';
import type { SensorPorts } from './sensors';
import type { SettingsState, SignalSettings } from './settings';
import type { TouchRecorder } from './touch';

export interface SignalServices {
  builder: DeviceSignalsBuilder;
  typing: TypingRegistry;
  touch: TouchRecorder;
  settings: SignalSettings;
  lastSent: LastSent;
  sensors: SensorPorts;
  clock: () => number;
}

const SignalsContext = createContext<SignalServices | null>(null);

export function SignalsProvider({
  value,
  children,
}: {
  value: SignalServices;
  children: ReactNode;
}) {
  return <SignalsContext.Provider value={value}>{children}</SignalsContext.Provider>;
}

export function useSignalServices(): SignalServices | null {
  return useContext(SignalsContext);
}

/** The settings, re-rendering on change. */
export function useSignalSettings(): SettingsState | null {
  const services = useContext(SignalsContext);
  const [state, setState] = useState(() => services?.settings.current ?? null);
  useEffect(() => {
    if (!services) return;
    return services.settings.subscribe(setState);
  }, [services]);
  return state;
}

export interface CadenceCapture {
  /** The text length went from `previous` to `next` (never the text itself). */
  change(previous: number, next: number): void;
  /** The entry is finished: its statistics may ride on the next decision. */
  complete(): void;
}

const NOOP: CadenceCapture = { change: () => undefined, complete: () => undefined };

/**
 * One recorder per mounted input (a new entry remounts the pad). Off when the person turned
 * the rhythm switch off: nothing is measured at all.
 */
export function useCadenceCapture(field: TypedField | undefined): CadenceCapture {
  const services = useContext(SignalsContext);
  const recorder = useRef(new CadenceRecorder());
  if (!services || !field) return NOOP;
  const on = () => services.settings.rhythmActive();
  return {
    change(previous, next) {
      if (on()) recorder.current.change(previous, next, services.clock());
    },
    complete() {
      if (on()) services.typing.commit(recorder.current.snapshot(field), services.clock());
      recorder.current.reset();
    },
  };
}

/**
 * Counts taps on everything inside it: a timestamp per touch start, never its coordinates or
 * its target. The event object is not read.
 */
export function TouchCapture({ children }: { children: ReactNode }) {
  const services = useContext(SignalsContext);
  return (
    <View
      style={{ flex: 1 }}
      testID="touch-capture"
      onTouchStart={() => {
        if (services?.settings.rhythmActive()) services.touch.tap(services.clock());
      }}
    >
      {children}
    </View>
  );
}
