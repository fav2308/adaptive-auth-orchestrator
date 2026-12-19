import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { isTyping, keyAction, matches, nextRow, normalize } from "@/shortcuts/keys";
import { keyLabel, shortcutsFor } from "@/shortcuts/shortcuts";

const press = (key: string, mods: Partial<{ metaKey: boolean; ctrlKey: boolean; altKey: boolean }> = {}) => ({
  key,
  metaKey: false,
  ctrlKey: false,
  altKey: false,
  ...mods,
});
const idle = { pendingG: false, typing: false, role: "analyst" as const };

describe("keyAction", () => {
  it("opens the palette with ⌘K or Ctrl+K, even while typing", () => {
    expect(keyAction(press("k", { metaKey: true }), idle)).toEqual({ type: "palette" });
    expect(keyAction(press("K", { ctrlKey: true }), { ...idle, typing: true })).toEqual({ type: "palette" });
    expect(keyAction(press("k", { ctrlKey: true, altKey: true }), idle)).toEqual({ type: "none" });
  });

  it("opens the verdict's confirmation with ⌘/Ctrl+Enter, even from the notes", () => {
    const confirm = { type: "hotkey", key: "mod+Enter" };
    expect(keyAction(press("Enter", { metaKey: true }), idle)).toEqual(confirm);
    expect(keyAction(press("Enter", { ctrlKey: true }), { ...idle, typing: true })).toEqual(confirm);
    expect(keyAction(press("Enter"), idle)).toEqual({ type: "none" });
  });

  it("keeps single keys for the text field while typing", () => {
    for (const key of ["?", "g", "t", "j", "1", "["]) {
      expect(keyAction(press(key), { ...idle, typing: true })).toEqual({ type: "none" });
    }
  });

  it("maps the single keys", () => {
    expect(keyAction(press("?"), idle)).toEqual({ type: "help" });
    expect(keyAction(press("t"), idle)).toEqual({ type: "tour" });
    expect(keyAction(press("j"), idle)).toEqual({ type: "row", step: 1 });
    expect(keyAction(press("k"), idle)).toEqual({ type: "row", step: -1 });
    expect(keyAction(press("2"), idle)).toEqual({ type: "hotkey", key: "2" });
    expect(keyAction(press("]"), idle)).toEqual({ type: "hotkey", key: "]" });
    expect(keyAction(press("x"), idle)).toEqual({ type: "none" });
    expect(keyAction(press("t", { ctrlKey: true }), idle)).toEqual({ type: "none" });
  });

  it("goes to a screen with g and a key, only to the role's screens", () => {
    expect(keyAction(press("g"), idle)).toEqual({ type: "pending" });
    const after = { ...idle, pendingG: true };
    expect(keyAction(press("h"), after)).toEqual({ type: "go", href: "/" });
    expect(keyAction(press("g"), after)).toEqual({ type: "go", href: "/glossary" });
    expect(keyAction(press("q"), after)).toEqual({ type: "go", href: "/reviews" });
    expect(keyAction(press("s"), after)).toEqual({ type: "none" });
    expect(keyAction(press("s"), { ...after, role: "finops" })).toEqual({ type: "go", href: "/showback" });
    expect(keyAction(press("q"), { ...after, role: null })).toEqual({ type: "none" });
    expect(keyAction(press("x"), after)).toEqual({ type: "none" });
  });
});

describe("helpers", () => {
  it("knows when the focus types text", () => {
    const text = document.createElement("input");
    const radio = Object.assign(document.createElement("input"), { type: "radio" });
    expect(isTyping(text)).toBe(true);
    expect(isTyping(document.createElement("textarea"))).toBe(true);
    expect(isTyping(radio)).toBe(false);
    expect(isTyping(document.createElement("a"))).toBe(false);
    expect(isTyping(null)).toBe(false);
  });

  it("moves between rows without leaving the list", () => {
    expect(nextRow(-1, 1, 3)).toBe(0);
    expect(nextRow(-1, -1, 3)).toBe(2);
    expect(nextRow(0, 1, 3)).toBe(1);
    expect(nextRow(2, 1, 3)).toBe(2);
    expect(nextRow(0, -1, 3)).toBe(0);
    expect(nextRow(-1, 1, 0)).toBe(-1);
  });

  it("matches every word, ignoring case and accents", () => {
    expect(normalize("Início")).toBe("inicio");
    expect(matches("Ir para o início", "INICIO")).toBe(true);
    expect(matches("Usar o tema escuro", "tema esc")).toBe(true);
    expect(matches("Usar o tema escuro", "tema claro")).toBe(false);
    expect(matches("qualquer", "")).toBe(true);
  });
});

describe("shortcut list", () => {
  it("lists only the role's screens and keys, with text in both languages", () => {
    const analyst = shortcutsFor("analyst");
    expect(analyst.map((group) => group.group)).toEqual(["global", "queue", "case"]);
    const ids = analyst.flatMap((group) => group.items.map((item) => item.id));
    expect(ids).toContain("goQueue");
    expect(ids).not.toContain("goShowback");
    expect(shortcutsFor("finops").map((group) => group.group)).toEqual(["global", "showback"]);
    expect(shortcutsFor(null).map((group) => group.group)).toEqual(["global"]);
    for (const role of ["analyst", "finops", null] as const) {
      for (const { group, items } of shortcutsFor(role)) {
        expect(ptBR.shortcuts.groups[group] && enUS.shortcuts.groups[group]).toBeTruthy();
        for (const item of items) expect(ptBR.shortcuts.items[item.id] && enUS.shortcuts.items[item.id]).toBeTruthy();
      }
    }
  });

  it("shows the modifier key of the platform", () => {
    expect(keyLabel("mod", true)).toBe("⌘");
    expect(keyLabel("mod", false)).toBe("Ctrl");
    expect(keyLabel("K", true)).toBe("K");
  });
});
