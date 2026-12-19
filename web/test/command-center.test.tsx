import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { enUS } from "@/i18n/en-US";
import type { Locale } from "@/i18n/messages";
import { ptBR } from "@/i18n/pt-BR";
import type { OperatorRole } from "@/lib/ops";
import type { SearchHit } from "@/lib/search";
import { CommandCenter } from "@/shortcuts/CommandCenter";
import { EVENTS } from "@/shortcuts/keys";

import { EVENT_ID } from "./fixtures";

const push = vi.fn();
const refresh = vi.fn();
const searchPalette = vi.fn<(query: unknown) => Promise<SearchHit[]>>(async () => []);
const setTheme = vi.fn<(theme: string) => Promise<void>>(async () => {});
const setLocale = vi.fn<(locale: string) => Promise<void>>(async () => {});

vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh }) }));
vi.mock("@/app/actions/search", () => ({ searchPalette: (query: unknown) => searchPalette(query) }));
vi.mock("@/theme/actions", () => ({ setTheme: (theme: string) => setTheme(theme) }));
vi.mock("@/i18n/actions", () => ({ setLocale: (locale: string) => setLocale(locale) }));

function mount(role: OperatorRole | null = "analyst", locale: Locale = "en-US") {
  const t = locale === "en-US" ? enUS : ptBR;
  return render(
    <CommandCenter
      role={role}
      locale={locale}
      labels={{ nav: t.nav, palette: t.palette, shortcuts: t.shortcuts, switchTo: t.language.switchTo }}
    />,
  );
}

const input = () => screen.getByRole("combobox");
const options = () => screen.getAllByRole("option").map((option) => option.textContent);

beforeEach(() => {
  for (const mock of [push, refresh, searchPalette, setTheme, setLocale]) mock.mockClear();
  document.body.innerHTML = "";
});

describe("palette", () => {
  it("says on <html> when the keys are listened to, and stops saying it when gone", () => {
    const { unmount } = mount();
    expect(document.documentElement.dataset.shortcuts).toBe("ready");
    unmount();
    expect(document.documentElement.dataset.shortcuts).toBeUndefined();
  });

  it("opens with Ctrl+K, lists the role's screens and actions, and runs the chosen one", async () => {
    mount();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    await userEvent.keyboard("{Control>}k{/Control}");
    expect(input()).toHaveFocus();
    expect(options()).toEqual(
      expect.arrayContaining(["Home", "Review queue", "Glossary", "Open this screen's guided tour"]),
    );
    expect(options()).not.toContain("Showback");
    await userEvent.type(input(), "queue");
    expect(options()).toEqual(["Review queue"]);
    await userEvent.keyboard("{Enter}");
    expect(push).toHaveBeenCalledWith("/reviews");
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });

  it("moves with the arrows and finds words without accents", async () => {
    mount("finops", "pt-BR");
    act(() => {
      window.dispatchEvent(new Event(EVENTS.palette));
    });
    await userEvent.type(input(), "inicio");
    expect(options()).toEqual(["Início"]);
    await userEvent.clear(input());
    await userEvent.type(input(), "tema");
    expect(options()).toHaveLength(3);
    const selected = () => screen.getByRole("option", { selected: true }).textContent;
    expect(selected()).toBe("Usar o tema escuro");
    await userEvent.keyboard("{ArrowDown}");
    expect(selected()).toBe("Usar o tema claro");
    expect(input()).toHaveAttribute("aria-activedescendant", "palette-option-1");
    await userEvent.keyboard("{ArrowUp}{ArrowUp}");
    expect(selected()).toBe("Usar o tema do sistema");
    await userEvent.keyboard("{Enter}");
    expect(document.documentElement.dataset.theme).toBe("system");
    expect(setTheme).toHaveBeenCalledWith("system");
  });

  it("opens a case by its full event id and shows the server's hits", async () => {
    searchPalette.mockResolvedValue([
      { kind: "case", eventId: EVENT_ID, consumerId: "pix-app", useCase: "pix", score: 72 },
    ]);
    mount();
    await userEvent.keyboard("{Control>}k{/Control}");
    await userEvent.type(input(), EVENT_ID.slice(0, 4));
    expect(await screen.findByRole("option", { name: /Case 3f1c2a9e/ })).toHaveTextContent(
      "pix-app · pix · score 72",
    );
    expect(searchPalette).toHaveBeenCalledWith(EVENT_ID.slice(0, 4));
    await userEvent.clear(input());
    await userEvent.type(input(), EVENT_ID.toUpperCase());
    const open = screen.getByRole("option", { name: "Open case 3f1c2a9e" });
    expect(screen.getByRole("option", { selected: true })).toBe(open);
    await userEvent.keyboard("{Enter}");
    expect(push).toHaveBeenCalledWith(`/reviews/${EVENT_ID}`);
  });

  it("says when nothing matches and searches nothing without a role", async () => {
    mount(null);
    await userEvent.keyboard("{Control>}k{/Control}");
    await userEvent.type(input(), "zzz qqq");
    expect(screen.getByRole("status")).toHaveTextContent("Nothing found.");
    await new Promise((resolve) => setTimeout(resolve, 250));
    expect(searchPalette).not.toHaveBeenCalled();
  });

  it("switches the language", async () => {
    mount("analyst", "pt-BR");
    await userEvent.keyboard("{Control>}k{/Control}");
    await userEvent.type(input(), "inglês");
    await userEvent.keyboard("{Enter}");
    expect(setLocale).toHaveBeenCalledWith("en-US");
  });
});

describe("shortcuts", () => {
  it("shows the role's shortcuts with ?, and says a shortcut never records a verdict", async () => {
    mount("analyst");
    await userEvent.keyboard("?");
    const help = screen.getByRole("dialog", { name: "Keyboard shortcuts" });
    expect(within(help).getByRole("heading", { name: "In a case" })).toBeInTheDocument();
    expect(within(help).queryByRole("heading", { name: "In the showback" })).not.toBeInTheDocument();
    expect(within(help).getByText(/never records a verdict/)).toBeInTheDocument();
    expect(within(help).getByText("Go to the review queue")).toBeInTheDocument();
    await userEvent.click(within(help).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("heading", { name: "Keyboard shortcuts" })).not.toBeInTheDocument();
  });

  it("goes to a screen with g then a key", async () => {
    mount("finops");
    await userEvent.keyboard("gs");
    expect(push).toHaveBeenCalledWith("/showback");
    await userEvent.keyboard("gq");
    expect(push).toHaveBeenCalledTimes(1);
  });

  it("chooses a verdict option with 1–3 without submitting, and walks the queue with j/k", async () => {
    const submit = vi.fn((event: Event) => event.preventDefault());
    mount();
    const page = document.createElement("div");
    page.innerHTML = `
      <a href="#a" data-row-link>a</a><a href="#b" data-row-link>b</a>
      <form><input type="radio" name="verdict" value="legitimate" data-hotkey="1">
      <input type="radio" name="verdict" value="fraud" data-hotkey="2"></form>`;
    document.body.append(page);
    page.querySelector("form")!.addEventListener("submit", submit);
    await userEvent.keyboard("2");
    expect(page.querySelector<HTMLInputElement>('[value="fraud"]')!.checked).toBe(true);
    expect(submit).not.toHaveBeenCalled();
    await userEvent.keyboard("j");
    expect(document.activeElement).toHaveAttribute("href", "#a");
    await userEvent.keyboard("j");
    expect(document.activeElement).toHaveAttribute("href", "#b");
    await userEvent.keyboard("k");
    expect(document.activeElement).toHaveAttribute("href", "#a");
  });

  it("asks the page's tour to open with t, and ignores keys typed in a field", async () => {
    const tour = vi.fn();
    window.addEventListener(EVENTS.tour, tour);
    mount();
    await userEvent.keyboard("t");
    expect(tour).toHaveBeenCalledOnce();
    const field = document.createElement("textarea");
    document.body.append(field);
    field.focus();
    fireEvent.keyDown(field, { key: "t" });
    fireEvent.keyDown(field, { key: "?" });
    expect(tour).toHaveBeenCalledOnce();
    expect(screen.queryByRole("dialog", { name: "Keyboard shortcuts" })).not.toBeInTheDocument();
    window.removeEventListener(EVENTS.tour, tour);
  });
});
