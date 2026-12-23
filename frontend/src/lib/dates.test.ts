import { describe, expect, it } from "vitest";

import { formatManaus, fromManausInput, relativeLabel, toManausInput } from "./dates";

describe("formatManaus", () => {
  it("exibe no fuso de Manaus mesmo com o dispositivo em outro fuso", () => {
    // 03:59 UTC de 12/12 = 23:59 de 11/12 em Manaus (sexta-feira)
    expect(formatManaus("2026-12-12T03:59:00Z")).toBe("sex., 11/12, 23:59");
    expect(formatManaus("2026-12-11T23:59:00-04:00")).toBe("sex., 11/12, 23:59");
  });
});

describe("relativeLabel", () => {
  const now = new Date("2026-12-07T14:30:00Z"); // seg 07/12 10:30 em Manaus

  it("amanhã", () => {
    expect(relativeLabel("2026-12-08T18:00:00Z", now)).toBe("amanhã");
  });

  it("hoje, considerando o dia de Manaus e não o UTC", () => {
    // 03:30 UTC de 08/12 ainda é 07/12 (23:30) em Manaus
    expect(relativeLabel("2026-12-08T03:30:00Z", now)).toBe("hoje");
  });

  it("atrasado", () => {
    expect(relativeLabel("2026-12-06T12:00:00Z", now)).toBe("atrasado");
  });

  it("em N dias e sem rótulo para datas distantes", () => {
    expect(relativeLabel("2026-12-12T03:59:00Z", now)).toBe("em 4 dias");
    expect(relativeLabel("2027-01-20T12:00:00Z", now)).toBeNull();
  });
});

describe("datetime-local", () => {
  it("ida e volta em horário de Manaus", () => {
    expect(toManausInput("2026-12-12T03:59:00Z")).toBe("2026-12-11T23:59");
    expect(fromManausInput("2026-12-14T18:00")).toBe("2026-12-14T18:00:00-04:00");
  });
});
