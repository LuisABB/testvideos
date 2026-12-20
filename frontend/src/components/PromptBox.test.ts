import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import PromptBox from "./PromptBox";
import { copyPrompt } from "../lib/copyPrompt";

describe("caja del prompt", () => {
  it("muestra el texto en monospace y el botón Copiar prompt", () => {
    const html = renderToStaticMarkup(createElement(PromptBox, { text: "1. Objetivo\nVideo de producto" }));
    expect(html).toContain("Copiar prompt");
    expect(html).toContain("prompt-box");
    expect(html).toContain("<pre>");
    expect(html).toContain("1. Objetivo");
    expect(html).toContain("Video de producto");
  });

  it("copia con el portapapeles y, si falla, usa el respaldo", async () => {
    let stored = "";
    await expect(copyPrompt("hola", { writeText: async (value) => { stored = value; } })).resolves.toBe(true);
    expect(stored).toBe("hola");

    let fallback = "";
    await expect(copyPrompt("otra", {
      writeText: async () => { throw new Error("denied"); },
      exec: (value) => { fallback = value; return true; },
    })).resolves.toBe(true);
    expect(fallback).toBe("otra");
  });
});
