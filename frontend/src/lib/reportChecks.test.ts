import { describe, expect, it } from "vitest";
import type { Report } from "../types";
import { pendingChecks, recommendationFor, WATER_RESISTANT_ADVICE } from "./reportChecks";

function report(): Report {
  return {
    analysis_id: "a",
    video_id: "v",
    filename: "53753fd2a49429666ca9aa2e2ec68243.mp4",
    created_at: "",
    disclaimer: "",
    category: "revisar",
    category_label: "REVISAR",
    global_risk_score: 2.94,
    visual_severity_peak: 0,
    global_formula: "",
    global_components: {},
    detector_confidence: 1,
    confidence_formula: "",
    summary: "",
    metadata: {
      duration_s: 15,
      width: 576,
      height: 766,
      fps: 24,
      aspect: "288:383",
      has_audio: true,
      video_codec: "h264",
      audio_codec: "aac",
      size_bytes: 1,
    },
    modules: {
      visual: {
        id: "visual",
        title: "Riesgo visual",
        status: "ok",
        status_detail: "",
        risk_score: 5,
        score_formula: "",
        category: "sin_alertas_importantes",
        category_label: "SIN ALERTAS IMPORTANTES",
        confidence: 1,
        confidence_basis: "",
        findings: [],
        notes: [],
        loop_observation: {
          start_s: 13.564,
          end_s: 14.608,
          duration_s: 1.043,
          period_s: 0.626,
          mean_hamming: 1,
          entra_en_hallazgo: false,
        },
      },
      commercial: {
        id: "commercial",
        title: "Comercial",
        status: "ok",
        status_detail: "",
        risk_score: 0,
        score_formula: "",
        category: "revisar",
        category_label: "REVISAR",
        confidence: null,
        confidence_basis: "",
        findings: [{
          id: "typo-1",
          module: "commercial",
          type: "typo",
          severity: "revisar",
          start_s: 3,
          end_s: 3,
          title: "Posible error de texto",
          reason: "El texto «water reeistant» se parece a «water resistant». No es un dictamen de infracción.",
          recommendation: "Relee el texto en pantalla.",
          confidence: 0.93,
          confidence_basis: "",
          metric_name: "edit_distance",
          metric_value: 1,
          metric_formula: "",
          metrics: {},
          evidence: [],
        }],
        notes: [],
      },
      product: {
        id: "product",
        title: "Producto",
        status: "skipped",
        status_detail: "No hay fotos del reloj.",
        risk_score: null,
        score_formula: "",
        category: null,
        category_label: null,
        confidence: null,
        confidence_basis: "",
        findings: [],
        notes: [],
      },
      ai: {
        id: "ai",
        title: "IA",
        status: "ok",
        status_detail: "",
        risk_score: 0,
        score_formula: "",
        category: "sin_alertas_importantes",
        category_label: "SIN ALERTAS IMPORTANTES",
        confidence: null,
        confidence_basis: "",
        findings: [],
        notes: [],
      },
      audio: {
        id: "audio",
        title: "Audio",
        status: "ok",
        status_detail: "",
        risk_score: 0,
        score_formula: "",
        category: "sin_alertas_importantes",
        category_label: "SIN ALERTAS IMPORTANTES",
        confidence: null,
        confidence_basis: "",
        findings: [],
        notes: [],
        transcript: { status: "unavailable", detail: "No hay motor de transcripción.", text: "", segments: [] },
      },
    },
    findings: [],
    checklist: [],
    policies: [],
    limitations: [],
    parent_video_id: null,
  };
}

describe("comprobaciones del informe", () => {
  it("pide contrastar water resistant sin darla por verdadera, falsa o infractora", () => {
    const text = recommendationFor(report().modules.commercial.findings[0]);
    expect(text).toContain(WATER_RESISTANT_ADVICE);
    expect(text.toLowerCase()).not.toContain("probabilidad");
  });

  it("lista fotos, transcripción y bucle como pendientes en el caso 53753", () => {
    const items = pendingChecks(report(), "pendiente");
    const ids = items.map((item) => item.id);
    expect(ids).toContain("moderacion");
    expect(ids).not.toContain("fidelidad");
    expect(ids).toContain("transcripcion");
    expect(ids).toContain("bucle");
    expect(ids).toContain("ocr_agua");
    expect(items.find((item) => item.id === "bucle")?.texto).toContain("13.564");
    expect(JSON.stringify(items)).not.toContain("%");
  });
});
