/**
 * Demo scenarios (ADR-0052 §3, demo-panel.md). One at a time; while one is on, every event the
 * app sends carries `source: "scenario"` and its id, so the orchestrator marks it as DEMO and
 * never learns from it. Every override is SYNTHETIC: far cells from a fixed list, a random
 * Wi-Fi hash. The active scenario persists across restarts (secure-store) until "Desligar",
 * and is used only while the bank reports demo mode.
 */
import { toHex } from '../device/encoding';
import type { SecureStorePort } from '../device/ports';
import type { DemoScenario } from '../signals/appSignals';
import { SCENARIOS } from '../signals/schema';

export const SCENARIO_KEY = 'orla.demo.scenario';

export const SCENARIO_IDS: readonly DemoScenario[] = SCENARIOS;

/** Fixed far cells (geohash precision 5, city centres), labelled for humans in the panel only. */
export const FAR_CELLS = [
  { id: 'recife', city: 'Recife', geohash: '7nx4n' },
  { id: 'porto_alegre', city: 'Porto Alegre', geohash: '6fet4' },
  { id: 'manaus', city: 'Manaus', geohash: '6xmq6' },
  { id: 'brasilia', city: 'Brasília', geohash: '6vjyn' },
] as const;

export type FarCellId = (typeof FAR_CELLS)[number]['id'];

/** Scenarios whose effect reaches only the shadow scorer `rules-v4` (ADR-0052 q17). */
export const SHADOW_ONLY: ReadonlySet<string> = new Set(['new_wifi', 'pix_burst']);

/** Scenarios that steer the orchestrator's simulators (demo directives). */
export const SERVER_DIRECTIVE: ReadonlySet<string> = new Set(['travel', 'sim_swap']);

export interface ActiveScenario {
  id: DemoScenario;
  /** travel: which far cell. */
  cell?: FarCellId;
  /** new_wifi: a random hash made when the scenario was turned on. */
  wifiHash?: string;
}

export function farCell(id: FarCellId | undefined) {
  return FAR_CELLS.find((c) => c.id === id) ?? FAR_CELLS[0];
}

type Listener = (scenario: ActiveScenario | null) => void;

function parse(raw: string | null): ActiveScenario | null {
  if (!raw) return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (typeof value !== 'object' || value === null) return null;
    const { id, cell, wifiHash } = value as Record<string, unknown>;
    if (typeof id !== 'string' || !SCENARIO_IDS.includes(id as DemoScenario)) return null;
    const out: ActiveScenario = { id: id as DemoScenario };
    if (id === 'travel') out.cell = farCell(cell as FarCellId).id;
    if (id === 'new_wifi') {
      if (typeof wifiHash !== 'string' || !/^[0-9a-f]{16}$/.test(wifiHash)) return null;
      out.wifiHash = wifiHash;
    }
    return out;
  } catch {
    return null;
  }
}

export class ScenarioStore {
  private listeners = new Set<Listener>();

  private constructor(
    private readonly store: SecureStorePort,
    private readonly randomBytes: (n: number) => Uint8Array,
    private value: ActiveScenario | null,
  ) {}

  static async load(
    store: SecureStorePort,
    randomBytes: (n: number) => Uint8Array,
  ): Promise<ScenarioStore> {
    return new ScenarioStore(store, randomBytes, parse(await store.get(SCENARIO_KEY)));
  }

  get current(): ActiveScenario | null {
    return this.value;
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private async save(next: ActiveScenario | null) {
    if (next) await this.store.set(SCENARIO_KEY, JSON.stringify(next));
    else await this.store.remove(SCENARIO_KEY);
    this.value = next;
    for (const listener of this.listeners) listener(next);
  }

  async activate(id: DemoScenario, cell?: FarCellId): Promise<ActiveScenario> {
    const next: ActiveScenario = { id };
    if (id === 'travel') next.cell = farCell(cell).id;
    if (id === 'new_wifi') next.wifiHash = toHex(this.randomBytes(8));
    await this.save(next);
    return next;
  }

  off(): Promise<void> {
    return this.save(null);
  }
}
