import { cpfDigits, isCpfQuery, maskCpfInput } from "@/lib/cpf";

import { SYNTHETIC_CPF } from "./fixtures";

const CPF = SYNTHETIC_CPF;

describe("the CPF typed in the palette", () => {
  it("is masked as 000.000.000-00 as far as the digits go", () => {
    expect(maskCpfInput("1")).toBe("1");
    expect(maskCpfInput("1000")).toBe("100.0");
    expect(maskCpfInput("1000554")).toBe("100.055.4");
    expect(maskCpfInput("1000554333")).toBe("100.055.433-3");
    expect(maskCpfInput(CPF)).toBe("100.055.433-39");
    // Typing over the mask keeps it; deleting the last digit drops its separator.
    expect(maskCpfInput("100.055.433-39")).toBe("100.055.433-39");
    expect(maskCpfInput("100.055.")).toBe("100.055");
  });

  it("leaves anything else as typed: ids with letters, long numbers, names", () => {
    expect(maskCpfInput("3f1c2a9e")).toBe("3f1c2a9e");
    expect(maskCpfInput("123456789012")).toBe("123456789012");
    expect(maskCpfInput("pix-app")).toBe("pix-app");
    expect(maskCpfInput("")).toBe("");
  });

  it("knows a complete CPF, with or without punctuation", () => {
    expect(isCpfQuery(CPF)).toBe(true);
    expect(isCpfQuery(" 100.055.433-39 ")).toBe(true);
    expect(isCpfQuery("100.055.433-3")).toBe(false);
    expect(isCpfQuery("3f1c2a9e")).toBe(false);
    expect(cpfDigits("100.055.433-39")).toBe(CPF);
    expect(cpfDigits("..-")).toBeNull();
    expect(cpfDigits("abc")).toBeNull();
  });
});
