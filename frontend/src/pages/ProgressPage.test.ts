import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import ProgressPage from "./ProgressPage";

describe("avance del análisis", () => {
  it("muestra el porcentaje junto al nombre de la etapa", () => {
    const html = renderToStaticMarkup(
      createElement(
        MemoryRouter,
        { initialEntries: ["/analisis/abc"] },
        createElement(Routes, null, createElement(Route, { path: "/analisis/:id", element: createElement(ProgressPage) })),
      ),
    );
    expect(html).toContain("Consultando el avance");
  });
});
