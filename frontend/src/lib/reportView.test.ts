import { describe, expect, it } from "vitest";
import type { Finding, Report } from "../types";
import { claudeTechnicalNote, fixesFor, footerDisclaimer, mainReason, mexicoPolicies, plainExplanation, problemFindings, publishChecklist } from "./reportView";

function finding(partial: Partial<Finding> & Pick<Finding, "id" | "type" | "title">): Finding {
  return {
    module: "visual",
    severity: "alto",
    start_s: 0,
    end_s: 1,
    reason: "Texto técnico con MAD 0.01.",
    recommendation: "Graba movimiento real.",
    confidence: 1,
    confidence_basis: "",
    metric_name: "mad",
    metric_value: 0,
    metric_formula: "",
    metrics: {},
    evidence: [],
    ...partial,
  };
}

function report(overrides: Partial<Report> = {}): Report {
  return {
    analysis_id: "a",
    video_id: "v",
    filename: "clip.mp4",
    created_at: "",
    disclaimer: "Este informe no es una aprobación de TikTok. Pipeline unificado experimental 2.1.1-exp sobre motor técnico.",
    category: "riesgo_alto",
    category_label: "Riesgo alto",
    global_risk_score: 100,
    visual_severity_peak: 100,
    global_formula: "",
    global_components: {},
    detector_confidence: 1,
    confidence_formula: "",
    summary: "",
    metadata: {
      duration_s: 15, width: 576, height: 766, fps: 24, aspect: "3:4", has_audio: true,
      video_codec: "h264", audio_codec: "aac", size_bytes: 1,
    },
    modules: {
      visual: {
        id: "visual", title: "Visual", status: "ok", status_detail: "", risk_score: 100,
        score_formula: "El riesgo visual mostrado es 100.00.", category: "riesgo_alto", category_label: "Riesgo alto",
        confidence: 1, confidence_basis: "", findings: [], notes: [],
      },
      commercial: {
        id: "commercial", title: "Comercial", status: "ok", status_detail: "", risk_score: 0,
        score_formula: "", category: "sin_alertas_importantes", category_label: "", confidence: null,
        confidence_basis: "", findings: [], notes: [],
      },
      ai: {
        id: "ai", title: "IA", status: "ok", status_detail: "", risk_score: 0,
        score_formula: "", category: null, category_label: null, confidence: null,
        confidence_basis: "", findings: [], notes: [], model_comment: null,
      },
      audio: {
        id: "audio", title: "Audio", status: "ok", status_detail: "", risk_score: 0,
        score_formula: "", category: null, category_label: null, confidence: null,
        confidence_basis: "", findings: [], notes: [],
      },
    },
    findings: [],
    checklist: [
      { id: "estaticos", text: "Revisa los tramos quietos.", state: "pendiente" },
      { id: "fidelidad", text: "Fotos del reloj.", state: "no_ejecutado" },
      { id: "reloj", text: "Comparar con fotos.", state: "no_ejecutado" },
    ],
    policies: [
      { id: "mx", title: "Imágenes estáticas", summary: "México las prohíbe.", source_url: "https://seller-mx.tiktok.com", consulted_at: "2026-12-09", known_updated_at: null, certainty: "oficial_mx", market: "MX", official: true, kind: "contenido", related_evidence: ["0–15 s"], fulfilled: false, manual_check: true },
      { id: "uk", title: "Reino Unido", summary: "Otro mercado.", source_url: null, consulted_at: null, known_updated_at: null, certainty: "verificar", market: "UK", official: true, kind: "otro_mercado", related_evidence: ["algo"], fulfilled: false, manual_check: true },
      { id: "none", title: "Sin fuente", summary: "Nada.", source_url: null, consulted_at: null, known_updated_at: null, certainty: "verificar", market: "ninguno", official: false, kind: "sin_fuente", related_evidence: [], fulfilled: false, manual_check: true },
    ],
    limitations: ["no mostrar"],
    parent_video_id: null,
    ...overrides,
  };
}

describe("informe visible", () => {
  it("explica el fotograma fijo en una frase y deja fuera la IA", () => {
    const body = report({
      findings: [
        finding({ id: "s", type: "still_frame", title: "Fotograma fijo", severity: "alto", start_s: 0, end_s: 15 }),
        finding({ id: "ai", type: "ai_hint", module: "ai", title: "Indicio", severity: "revisar" }),
        finding({ id: "p", type: "presenter", title: "Persona", severity: "info" }),
      ],
    });
    expect(mainReason(body)).toBe("No se detecta a nadie moviéndose: la mano y la pose casi no cambian.");
    expect(problemFindings(body).map((item) => item.id)).toEqual(["s"]);
    expect(plainExplanation(body.findings[0])).not.toMatch(/MAD|HSV/);
  });

  it("junta las recomendaciones repetidas de poco movimiento", () => {
    const body = report({
      recomendaciones: [
        { codigo: "a", texto: "En 1.0–2.0 s hay poco movimiento útil; añade interacción.", inicio: 1, fin: 2, fuente: "openai" },
        { codigo: "b", texto: "En 8.0–9.0 s hay poco movimiento útil; añade interacción.", inicio: 8, fin: 9, fuente: "openai" },
      ],
    });
    const fixes = fixesFor(body);
    expect(fixes).toHaveLength(1);
    expect(fixes[0].ranges).toEqual(["0:01.0–0:02.0", "0:08.0–0:09.0"]);
  });

  it("deja la lista previa sin fotos del reloj y solo políticas MX con evidencia", () => {
    const body = report();
    expect(publishChecklist(body).map((item) => item.id)).toEqual(["estaticos"]);
    expect(mexicoPolicies(body).map((item) => item.id)).toEqual(["mx"]);
  });

  it("esconde el error crudo de Claude y el texto 2.1.1-exp del pie", () => {
    const body = report({
      ia_providers: { claude: { status: "error", detail: "HTTP 404 claude-sonnet-4-5 model_not_found {raw}" } },
    });
    const note = claudeTechnicalNote(body);
    expect(note).toContain("ya no responde");
    expect(note).not.toContain("{raw}");
    const footer = footerDisclaimer(body.disclaimer);
    expect(footer).not.toMatch(/2\.1\.1-exp/);
    expect(footer.toLowerCase()).toContain("no es una aprobación de tiktok");
  });
});
