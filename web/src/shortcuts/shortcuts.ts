import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";

export type ShortcutId = keyof Messages["shortcuts"]["items"];
export type ShortcutGroup = keyof Messages["shortcuts"]["groups"];

export interface Shortcut {
  id: ShortcutId;
  /** Each inner list is one way to type it; "mod" is ⌘ on a Mac and Ctrl elsewhere. */
  keys: string[][];
}

/** What the "?" help lists, per role: what `keyAction` and the page's hotkeys do. */
export function shortcutsFor(role: OperatorRole | null): { group: ShortcutGroup; items: Shortcut[] }[] {
  const global: Shortcut[] = [
    { id: "palette", keys: [["mod", "K"]] },
    { id: "help", keys: [["?"]] },
    { id: "goHome", keys: [["G", "H"]] },
    ...(role === "analyst" ? [{ id: "goQueue" as const, keys: [["G", "Q"]] }] : []),
    ...(role === "finops" ? [{ id: "goShowback" as const, keys: [["G", "S"]] }] : []),
    ...(role ? [{ id: "goDecisions" as const, keys: [["G", "D"]] }] : []),
    ...(role ? [{ id: "goPolicies" as const, keys: [["G", "P"]] }] : []),
    { id: "goGlossary", keys: [["G", "G"]] },
    { id: "tour", keys: [["T"]] },
  ];
  const groups: { group: ShortcutGroup; items: Shortcut[] }[] = [{ group: "global", items: global }];
  if (role === "analyst") {
    groups.push(
      {
        group: "queue",
        items: [
          { id: "rows", keys: [["J"], ["K"]] },
          { id: "open", keys: [["Enter"]] },
        ],
      },
      {
        group: "case",
        items: [
          { id: "verdict", keys: [["1"], ["2"], ["3"]] },
          { id: "confirm", keys: [["mod", "Enter"]] },
        ],
      },
    );
  }
  if (role === "finops") {
    groups.push({ group: "showback", items: [{ id: "months", keys: [["["], ["]"]] }] });
  }
  return groups;
}

/** How to show a key: "mod" becomes ⌘ on a Mac and Ctrl elsewhere. */
export function keyLabel(key: string, mac: boolean): string {
  return key === "mod" ? (mac ? "⌘" : "Ctrl") : key;
}
