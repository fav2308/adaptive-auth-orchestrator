import type { OperatorRole } from "@/lib/ops";

/**
 * Keyboard shortcuts of the dashboard (ADR-0043), as pure functions so they are tested
 * without a browser. A shortcut never records anything: the verdict keys only choose an
 * option; recording still needs the button.
 */

/** Window events that open the palette, the shortcuts help or the screen's tour. */
export const EVENTS = {
  palette: "aao:palette",
  help: "aao:shortcuts",
  tour: "aao:tour",
} as const;

/** "g" then a key: go to a screen. The role decides which screens exist. */
const GO: Record<string, { href: string; roles: OperatorRole[] | null }> = {
  h: { href: "/", roles: null },
  g: { href: "/glossary", roles: null },
  d: { href: "/decisions", roles: ["analyst", "finops"] },
  p: { href: "/policies", roles: ["analyst", "finops"] },
  q: { href: "/reviews", roles: ["analyst"] },
  s: { href: "/showback", roles: ["finops"] },
};

/** Keys that press the element of the page marked `data-hotkey` with that key. */
export const HOTKEYS = ["1", "2", "3", "[", "]"] as const;

export type KeyAction =
  | { type: "palette" }
  | { type: "help" }
  | { type: "tour" }
  | { type: "go"; href: string }
  | { type: "row"; step: 1 | -1 }
  | { type: "hotkey"; key: string }
  | { type: "pending" }
  | { type: "none" };

export interface KeyInput {
  key: string;
  metaKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
}

/**
 * What a key press means. `pendingG` says the previous key was "g". `typing` says the focus
 * is in a text field: then only ⌘K/Ctrl+K works, so the keys keep their meaning there.
 */
export function keyAction(
  input: KeyInput,
  context: { pendingG: boolean; typing: boolean; role: OperatorRole | null },
): KeyAction {
  const key = input.key.length === 1 ? input.key.toLowerCase() : input.key;
  if ((input.metaKey || input.ctrlKey) && !input.altKey && key === "k") return { type: "palette" };
  // Opens the verdict's confirmation, even from the notes field; it never records by itself.
  if ((input.metaKey || input.ctrlKey) && !input.altKey && input.key === "Enter") {
    return { type: "hotkey", key: "mod+Enter" };
  }
  if (context.typing || input.metaKey || input.ctrlKey || input.altKey) return { type: "none" };
  if (context.pendingG) {
    const target = GO[key];
    if (target && (target.roles === null || (context.role && target.roles.includes(context.role)))) {
      return { type: "go", href: target.href };
    }
    return { type: "none" };
  }
  switch (input.key) {
    case "?":
      return { type: "help" };
    case "g":
      return { type: "pending" };
    case "t":
      return { type: "tour" };
    case "j":
      return { type: "row", step: 1 };
    case "k":
      return { type: "row", step: -1 };
  }
  if ((HOTKEYS as readonly string[]).includes(input.key)) return { type: "hotkey", key: input.key };
  return { type: "none" };
}

/**
 * Says on `<html data-shortcuts="ready">` that the keys are listened to: before hydration a
 * key press does nothing, and browser tests wait for this instead of guessing a delay.
 */
export function markShortcutsReady(ready: boolean): void {
  if (ready) document.documentElement.dataset.shortcuts = "ready";
  else delete document.documentElement.dataset.shortcuts;
}

/** Whether the focus is somewhere a key types text (then single-key shortcuts stay off). */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) return true;
  if (target instanceof HTMLInputElement) {
    return !["radio", "checkbox", "button", "submit", "reset"].includes(target.type);
  }
  return false;
}

/** The index to focus among `count` rows after a step, from the current one (-1: none). */
export function nextRow(current: number, step: 1 | -1, count: number): number {
  if (count === 0) return -1;
  if (current < 0) return step === 1 ? 0 : count - 1;
  return Math.min(count - 1, Math.max(0, current + step));
}

/** Lower case, no accents: "Início" is found by "inicio". */
export function normalize(text: string): string {
  return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

/** Whether every word of the query is in the text. */
export function matches(text: string, query: string): boolean {
  const haystack = normalize(text);
  return normalize(query)
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}
