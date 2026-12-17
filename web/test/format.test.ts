import { formatBRL, formatDateTime } from "@/lib/format";

describe("format", () => {
  it("formats BRL from decimal strings in each language", () => {
    expect(formatBRL("1234.5", "pt-BR").replace(/\s/g, " ")).toBe("R$ 1.234,50");
    expect(formatBRL("1234.5", "en-US")).toBe("R$1,234.50");
    expect(formatBRL("0.0045", "pt-BR", 4).replace(/\s/g, " ")).toBe("R$ 0,0045");
  });

  it("keeps precision beyond floats", () => {
    expect(formatBRL("90071992547409.93", "en-US")).toBe("R$90,071,992,547,409.93");
  });

  it("shows times in Brasília", () => {
    expect(formatDateTime("2026-12-15T12:00:00Z", "pt-BR")).toBe("15/12/2026, 09:00");
    expect(formatDateTime("2026-12-15T12:00:00Z", "en-US")).toBe("12/15/26, 9:00 AM");
  });
});
