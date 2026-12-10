import type { Finding, Report } from "../types";

export const WATER_RESISTANT_ADVICE =
  "Contrasta el texto con las especificaciones reales del producto. El OCR no lo declara verdadero, falso ni infractor.";

export interface PendingCheck {
  id: string;
  estado: string;
  texto: string;
}

export function recommendationFor(finding: Pick<Finding, "reason" | "recommendation">): string {
  const blob = `${finding.reason} ${finding.recommendation}`.toLowerCase();
  if (blob.includes("water resistant") && !finding.recommendation.includes("especificaciones reales")) {
    return `${finding.recommendation} ${WATER_RESISTANT_ADVICE}`;
  }
  return finding.recommendation;
}

export function loopReviewFinding(report: Report): Finding | null {
  const observation = report.modules.visual.loop_observation;
  if (!observation) return null;
  const already = report.findings.some((item) => item.type === "loop" || item.type === "loop_revision");
  if (already) return null;
  return {
    id: "loop-revision",
    module: "visual",
    type: "loop_revision",
    severity: "revisar",
    start_s: observation.start_s,
    end_s: observation.end_s,
    title: "Bucle para revisar",
    reason: `Se midió un bucle de ${observation.start_s.toFixed(3)} s a ${observation.end_s.toFixed(3)} s (${observation.duration_s.toFixed(3)} s, periodo ${observation.period_s.toFixed(3)} s). Conviene revisar ese intervalo. Esta medición no afirma que el bucle infrinja las políticas de TikTok.`,
    recommendation: "Mira el intervalo y decide si ese plano debe cambiar. El detector no lo trata como una infracción y no modifica el riesgo calculado.",
    confidence: 1,
    confidence_basis: "El intervalo sale de la medición del bucle. No es una probabilidad de sanción.",
    metric_name: "duracion_bucle_s",
    metric_value: observation.duration_s,
    metric_formula: "Fin del bucle menos inicio. No entra en la fórmula de riesgo si dura menos que el mínimo de un hallazgo.",
    metrics: { period_s: observation.period_s },
    technical_severity: 0,
    technical_severity_basis: "No entra en la gravedad técnica ni en el riesgo. Es una revisión, no una sanción.",
    evidence: [],
  };
}

export function pendingChecks(report: Report, moderationOutcome?: string): PendingCheck[] {
  const stored = report.comprobaciones_pendientes;
  const items: PendingCheck[] = stored ? stored.map((item) => ({ ...item })) : [];
  if (!stored) {
    const product = report.modules.product;
    if (product.status === "skipped" || product.status === "unavailable" || product.status === "error") {
      items.push({
        id: "fidelidad",
        estado: "no_ejecutada",
        texto: "La fidelidad del producto no se evaluó porque no hay fotografías de referencia.",
      });
    }
    const transcript = report.modules.audio.transcript;
    if (transcript && ["unavailable", "error", "skipped"].includes(transcript.status)) {
      items.push({
        id: "transcripcion",
        estado: "no_ejecutada",
        texto: transcript.detail || "La transcripción de audio no está disponible.",
      });
    }
    const loop = report.modules.visual.loop_observation;
    if (loop) {
      items.push({
        id: "bucle",
        estado: "revision_humana",
        texto: `Hay un bucle de ${loop.start_s.toFixed(3)} s a ${loop.end_s.toFixed(3)} s. Hay que revisarlo. No afirma una infracción de TikTok.`,
      });
    }
    const water = report.modules.commercial.findings.some((finding) =>
      `${finding.reason} ${finding.recommendation}`.toLowerCase().includes("water resistant"),
    );
    if (water) {
      items.push({
        id: "ocr_agua",
        estado: "revision_humana",
        texto: `El OCR encontró un texto parecido a «water resistant». ${WATER_RESISTANT_ADVICE}`,
      });
    }
    const seen = new Set(items.map((item) => item.id));
    for (const check of report.checklist) {
      if (["pendiente", "no_ejecutado", "manual"].includes(check.state) && !seen.has(check.id)) {
        items.push({ id: check.id, estado: check.state, texto: check.text });
      }
    }
  }
  if (moderationOutcome === "pendiente" && !items.some((item) => item.id === "moderacion")) {
    items.unshift({
      id: "moderacion",
      estado: "revision_humana",
      texto: "El resultado de moderación sigue pendiente. No sale del cálculo del detector y no es una lectura de TikTok.",
    });
  }
  return items;
}
