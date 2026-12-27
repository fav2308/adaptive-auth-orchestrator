/**
 * Web build only (a recording target, not a product; mobile/README). Metro picks this file
 * for `--platform web`; the phone bundle uses `expoSensors.ts`.
 *
 * A browser is not a phone: no location fix, no Wi-Fi name, no device flags are read. Every
 * section degrades to null (or "unavailable"), as on a phone that says no; the demo panel's
 * SYNTHETIC scenarios still fill theirs.
 */
import { unavailableSensors, type SensorPorts } from './sensors';

export const expoSensors: SensorPorts = unavailableSensors;
