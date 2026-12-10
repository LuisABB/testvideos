import { describe, expect, it } from "vitest";
import { DATASET_WARNING, DETECTOR_ALERT, FOLDER_LABEL, NO_PROBABILITY, PREDICTOR_STATUS, TIKTOK_OUTCOMES } from "./datasetCopy";

describe("textos del dataset", () => {
  it("separa la etiqueta de carpeta de la alerta del detector", () => {
    expect(FOLDER_LABEL).not.toBe(DETECTOR_ALERT);
    expect(FOLDER_LABEL.toLowerCase()).toContain("carpeta");
    expect(DETECTOR_ALERT.toLowerCase()).toContain("marco");
  });

  it("advierte que el lote no predice decisiones futuras", () => {
    expect(DATASET_WARNING.toLowerCase()).toContain("no garantizan");
  });

  it("nombra el estado del predictor sin mostrar un porcentaje", () => {
    expect(PREDICTOR_STATUS.insuficientes_datos).toBe("Insuficientes datos");
    expect(PREDICTOR_STATUS.no_calibrado).not.toBe(PREDICTOR_STATUS.validado);
    expect(NO_PROBABILITY.toLowerCase()).toContain("no hay una probabilidad");
    expect(NO_PROBABILITY.includes("%")).toBe(false);
  });

  it("ofrece los cinco resultados de TikTok sin convertirlos en una probabilidad", () => {
    expect(TIKTOK_OUTCOMES.map((item) => item.value)).toEqual([
      "aceptado",
      "rechazado",
      "sancionado",
      "pendiente",
      "desconocido",
    ]);
    expect(TIKTOK_OUTCOMES.some((item) => item.label.includes("%"))).toBe(false);
  });
});
