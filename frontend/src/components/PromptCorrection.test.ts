import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import PromptCorrection from "./PromptCorrection";

describe("sección del prompt corregido", () => {
  it("muestra el original, el análisis, el contador y el botón de copia", () => {
    const html = renderToStaticMarkup(createElement(PromptCorrection, {
      original: "Reloj bonito en la muñeca",
      correction: {
        status: "ok",
        source: "openai",
        analisis: "La esfera cambió porque el prompt no fijó el diseño.",
        prompt_corregido: "Plano continuo del reloj plateado con esfera negra.",
        cambios: ["Se describió la esfera según la foto del SKU."],
        char_limit: 4000,
      },
    }));
    expect(html).toContain("Prompt con el que se generó el video");
    expect(html).toContain("Reloj bonito en la muñeca");
    expect(html).toContain("Análisis");
    expect(html).toContain("La esfera cambió");
    expect(html).toContain("Prompt corregido");
    expect(html).toContain("Copiar prompt corregido");
    expect(html).toContain("51 / 4000 caracteres");
    expect(html).toContain("Cambios vs. tu prompt");
    expect(html).toContain("Se describió la esfera");
  });

  it("muestra el aviso de plantilla cuando no hay modelo", () => {
    const html = renderToStaticMarkup(createElement(PromptCorrection, {
      correction: {
        status: "fallback",
        source: "plantilla",
        notice: "No hay OPENAI_API_KEY en el servidor. Se muestra el prompt de plantilla armado con el informe.",
        analisis: "No se ejecutó el análisis con el modelo.",
        prompt_corregido: "1. Objetivo\nVideo de producto",
        cambios: [],
        char_limit: 4000,
      },
    }));
    expect(html).toContain("No hay OPENAI_API_KEY");
    expect(html).toContain("1. Objetivo");
    expect(html).not.toContain("Cambios vs. tu prompt");
  });
});
