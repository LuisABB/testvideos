import { describe, expect, it } from "vitest";
import { approvalLanguage, categoryLabel, formatTime, outcomeLabel, segmentLabel } from "./format";

describe("formato", () => {
  it("escribe el tiempo con décimas", () => {
    expect(formatTime(0)).toBe("0:00.0");
    expect(formatTime(3.2)).toBe("0:03.2");
    expect(formatTime(75.4)).toBe("1:15.4");
  });

  it("traduce categorías sin lenguaje de aprobación", () => {
    expect(categoryLabel("riesgo_alto")).toBe("Riesgo alto");
    expect(categoryLabel("revisar")).toBe("Revisar");
    expect(categoryLabel("sin_alertas_importantes")).toBe("Sin alertas importantes");
    expect(categoryLabel(null)).toBe("No evaluado");
    expect(approvalLanguage(categoryLabel("sin_alertas_importantes"))).toBe(false);
  });

  it("no presenta el resultado de moderación como una lectura de TikTok", () => {
    expect(outcomeLabel("pendiente")).toBe("Pendiente");
    expect(outcomeLabel("sancionado")).toBe("Sancionado, anotado a mano");
    expect(outcomeLabel("sin_sancion_conocida")).toBe("Sin sanción conocida");
    expect(outcomeLabel("aceptado")).toBe("Aceptado, indicado por el usuario");
    expect(approvalLanguage(outcomeLabel("aceptado"))).toBe(false);
    expect(approvalLanguage(outcomeLabel("sin_sancion_conocida"))).toBe(false);
  });

  it("distingue un corte de movimiento", () => {
    expect(segmentLabel("cut")).toBe("Corte");
    expect(segmentLabel("motion")).toBe("Movimiento");
    expect(segmentLabel("frozen")).toBe("Congelado");
  });
});
