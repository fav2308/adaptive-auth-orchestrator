import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { isCurrent } from "@/components/shell/NavLink";
import { PageBar } from "@/components/shell/PageBar";
import { RoleNav } from "@/components/shell/RoleNav";
import { Sidebar } from "@/components/shell/Sidebar";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { DEFAULT_THEME, isTheme, resolveTheme } from "@/theme/theme";
import { ThemeSwitch } from "@/theme/ThemeSwitch";

let pathname = "/";
const setTheme = vi.fn<(theme: string) => Promise<void>>(async () => {});

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn() }),
  usePathname: () => pathname,
}));
vi.mock("@/i18n/actions", () => ({ setLocale: vi.fn(async () => {}) }));
vi.mock("@/theme/actions", () => ({ setTheme: (theme: string) => setTheme(theme) }));

describe("navigation", () => {
  it("marks home only on itself and a screen on its subpaths too", () => {
    expect(isCurrent("/", "/")).toBe(true);
    expect(isCurrent("/reviews", "/")).toBe(false);
    expect(isCurrent("/reviews/3f1c2a9e", "/reviews")).toBe(true);
    expect(isCurrent("/reviewsx", "/reviews")).toBe(false);
  });

  it("gives the analyst the review queue and not the showback", () => {
    pathname = "/reviews/3f1c2a9e-0000-4000-8000-000000000001";
    render(<RoleNav role="analyst" t={enUS} />);
    expect(screen.getByRole("link", { name: "Review queue" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current");
    expect(screen.queryByRole("link", { name: "Showback" })).not.toBeInTheDocument();
    expect(screen.getByText("Operations")).toBeInTheDocument();
  });

  it("gives FinOps the showback and both roles the glossary", () => {
    pathname = "/showback";
    render(<RoleNav role="finops" t={ptBR} />);
    expect(screen.getByRole("link", { name: "Showback" })).toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("link", { name: "Fila de revisão" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Glossário" })).toHaveAttribute("href", "/glossary");
  });

  it("offers only the glossary when the role is unknown", () => {
    pathname = "/";
    render(<RoleNav role={null} t={enUS} />);
    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual(["/glossary"]);
  });
});

describe("Sidebar", () => {
  it("says who is operating, in which environment, with theme and language controls", () => {
    pathname = "/";
    render(
      <Sidebar operator={{ operator_id: "ana", role: "analyst" }} locale="pt-BR" theme="dark" t={ptBR} />,
    );
    const identity = screen.getByRole("region", { name: "Operador" });
    expect(identity).toHaveAttribute("data-tour", "identity");
    expect(within(identity).getByText("Operador ana")).toBeInTheDocument();
    expect(within(identity).getByText("Analista de fraude")).toBeInTheDocument();
    expect(screen.getByText("SINTÉTICO")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Idioma" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Tema" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Buscar/ })).toHaveAttribute(
      "aria-keyshortcuts",
      "Control+K Meta+K",
    );
  });

  it("still renders without an operator (the API is down)", () => {
    render(<Sidebar operator={null} locale="en-US" theme="light" t={enUS} />);
    expect(screen.queryByRole("region", { name: "Operator" })).not.toBeInTheDocument();
    expect(screen.getByText("SYNTHETIC")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Glossary" })).toBeInTheDocument();
  });
});

describe("PageBar", () => {
  it("links every crumb but the last, which is the current page", () => {
    render(
      <PageBar
        crumbs={[{ label: "Operations" }, { label: "Review queue", href: "/reviews" }, { label: "Case 3f1c2a9e" }]}
        t={enUS}
      />,
    );
    const trail = screen.getByRole("navigation", { name: "You are here" });
    expect(within(trail).getByRole("link", { name: "Review queue" })).toHaveAttribute("href", "/reviews");
    expect(within(trail).getByText("Case 3f1c2a9e")).toHaveAttribute("aria-current", "page");
    expect(within(trail).getAllByRole("link")).toHaveLength(1);
  });
});

describe("theme", () => {
  beforeEach(() => {
    setTheme.mockClear();
    document.documentElement.removeAttribute("data-theme");
  });

  it("resolves the saved theme, falling back to dark", () => {
    expect(DEFAULT_THEME).toBe("dark");
    expect(resolveTheme("light")).toBe("light");
    expect(resolveTheme("system")).toBe("system");
    expect(resolveTheme("neon")).toBe("dark");
    expect(resolveTheme(undefined)).toBe("dark");
    expect(isTheme("dark")).toBe(true);
    expect(isTheme(1)).toBe(false);
  });

  it("applies the chosen theme at once and saves it", async () => {
    render(
      <ThemeSwitch
        theme="dark"
        labels={{ label: "Theme", dark: "Dark", light: "Light", system: "System" }}
      />,
    );
    expect(screen.getByRole("button", { name: "Dark" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Light" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(screen.getByRole("button", { name: "Light" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Dark" })).toHaveAttribute("aria-pressed", "false");
    expect(setTheme).toHaveBeenCalledWith("light");
  });
});
