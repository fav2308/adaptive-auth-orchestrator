import { enUS } from "@/i18n/en-US";
import {
  DEFAULT_LOCALE,
  format,
  isLocale,
  LOCALES,
  messagesFor,
  otherLocale,
  resolveLocale,
} from "@/i18n/messages";
import { ptBR } from "@/i18n/pt-BR";

// Lists (help bullets) are walked like objects: their items are keyed by index.
type Tree = { [key: string]: string | string[] | Tree };

function leaves(tree: Tree, prefix = ""): Record<string, string> {
  return Object.entries(tree).reduce<Record<string, string>>((acc, [key, value]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") return { ...acc, [path]: value };
    return { ...acc, ...leaves(value as Tree, path) };
  }, {});
}

const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe("dictionaries", () => {
  const pt = leaves(ptBR);
  const en = leaves(enUS);

  it("have the same keys in both languages", () => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(pt).sort());
  });

  it("have no empty text and the same placeholders", () => {
    for (const [key, text] of Object.entries(pt)) {
      expect(text.trim(), key).not.toBe("");
      expect(en[key]?.trim(), key).not.toBe("");
      expect(placeholders(en[key] ?? ""), key).toEqual(placeholders(text));
    }
  });

  it("are actually translated", () => {
    expect(en["app.subtitle"]).not.toBe(pt["app.subtitle"]);
    expect(messagesFor("en-US")).toBe(enUS);
    expect(messagesFor("pt-BR")).toBe(ptBR);
  });
});

describe("locale", () => {
  it.each([
    ["en-US", null, "en-US"],
    ["pt-BR", "en-US,en;q=0.9", "pt-BR"],
    [undefined, "pt-PT,pt;q=0.9", "pt-BR"],
    [undefined, "en-GB,en;q=0.8", "en-US"],
    [undefined, "fr-FR", "en-US"],
    [undefined, "*", DEFAULT_LOCALE],
    [undefined, null, DEFAULT_LOCALE],
    ["xx", "", DEFAULT_LOCALE],
  ])("saved %s + Accept-Language %s → %s", (saved, header, expected) => {
    expect(resolveLocale(saved, header)).toBe(expected);
  });

  it("toggles between the two languages only", () => {
    for (const locale of LOCALES) expect(otherLocale(otherLocale(locale))).toBe(locale);
    expect(otherLocale("pt-BR")).toBe("en-US");
    expect(isLocale("es-ES")).toBe(false);
  });

  it("fills placeholders and keeps unknown ones", () => {
    expect(format("Operador {operator} {x}", { operator: "ana" })).toBe("Operador ana {x}");
  });
});
