import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ErrorPanel } from "@/components/ErrorPanel";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { RoleHome } from "@/components/RoleHome";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";

const refresh = vi.fn();
const setLocale = vi.fn<(locale: string) => Promise<void>>(async () => {});

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@/i18n/actions", () => ({ setLocale: (locale: string) => setLocale(locale) }));

describe("LanguageSwitch", () => {
  beforeEach(() => {
    refresh.mockClear();
    setLocale.mockClear();
  });

  it("is an accessible switch that flips pt-BR to en-US", async () => {
    render(<LanguageSwitch locale="pt-BR" label="Idioma" switchTo="Mudar para inglês" />);
    const toggle = screen.getByRole("switch", { name: "Idioma" });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    await userEvent.click(toggle);
    expect(setLocale).toHaveBeenCalledWith("en-US");
    expect(refresh).toHaveBeenCalled();
  });

  it("flips en-US back to pt-BR, also with the keyboard", async () => {
    render(<LanguageSwitch locale="en-US" label="Language" switchTo="Switch to Portuguese" />);
    const toggle = screen.getByRole("switch", { name: "Language" });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    toggle.focus();
    await userEvent.keyboard("{Enter}");
    expect(setLocale).toHaveBeenCalledWith("pt-BR");
  });
});

describe("RoleHome", () => {
  it("shows the analyst's screens in Portuguese", () => {
    render(<RoleHome operator={{ operator_id: "ana", role: "analyst" }} t={ptBR} />);
    expect(screen.getByText("Analista de fraude")).toBeInTheDocument();
    expect(screen.getByText("Operador ana")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Fila de revisão" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Showback" })).not.toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "Abrir" }).map((a) => a.getAttribute("href"));
    expect(links).toEqual(["/reviews", "/reviews"]);
    expect(screen.queryByText("Em breve")).not.toBeInTheDocument();
  });

  it("shows FinOps screens in English", () => {
    render(<RoleHome operator={{ operator_id: "bia", role: "finops" }} t={enUS} />);
    expect(screen.getByText("FinOps")).toBeInTheDocument();
    for (const name of ["Showback", "Budgets", "LLM cost"]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    expect(screen.queryByRole("heading", { name: "Review queue" })).not.toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "Open" }).map((a) => a.getAttribute("href"));
    expect(links).toEqual(["/showback", "/showback#budgets", "/showback#llm"]);
  });
});

describe("ErrorPanel", () => {
  it.each([
    ["not_configured", ptBR.errors.notConfigured],
    ["unauthorized", ptBR.errors.unauthorized],
    ["forbidden", ptBR.errors.forbidden],
    ["unavailable", ptBR.errors.unavailable],
    ["http", ptBR.errors.unavailable],
  ] as const)("explains %s", (kind, text) => {
    render(<ErrorPanel kind={kind} t={ptBR} />);
    expect(screen.getByRole("alert")).toHaveTextContent(text);
  });
});
