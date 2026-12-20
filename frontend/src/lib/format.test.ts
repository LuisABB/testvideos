import { describe, expect, it } from "vitest";
import { approvalLanguage, categoryLabel, formatTime, outcomeLabel, safetyVerdict, segmentLabel } from "./format";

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

  it("pinta la seguridad en 80 y en 50", () => {
    expect(safetyVerdict(20).band).toBe("bajo");
    expect(safetyVerdict(20).safety).toBe(80);
    expect(safetyVerdict(20).label).toBe("Bajo riesgo");
    expect(safetyVerdict(16.01).band).toBe("bajo");
    expect(safetyVerdict(16.01).safety).toBe(83.99);
    expect(safetyVerdict(20.01).band).toBe("revisar");
    expect(safetyVerdict(50).band).toBe("revisar");
    expect(safetyVerdict(50).label).toBe("Revisar");
    expect(safetyVerdict(50.01).band).toBe("alto");
    expect(safetyVerdict(50.01).label).toBe("Riesgo alto");
    expect(safetyVerdict(100).band).toBe("alto");
    expect(approvalLanguage(safetyVerdict(16.01).label)).toBe(false);
    const historial = safetyVerdict(16.01);
    const informe = safetyVerdict(16.01);
    expect(historial).toEqual(informe);
    expect(historial.safety).toBe(83.99);
    expect(historial.label).toBe("Bajo riesgo");
  });

  it("distingue un corte de movimiento", () => {
    expect(segmentLabel("cut")).toBe("Corte");
    expect(segmentLabel("motion")).toBe("Movimiento");
    expect(segmentLabel("frozen")).toBe("Congelado");
  });
});
