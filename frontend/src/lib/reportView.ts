import type { Finding, PolicyRule, Report } from "../types";
import { formatTime } from "./format";

const SEVERITY_RANK: Record<string, number> = { alto: 0, revisar: 1, info: 2 };

const PLAIN: Record<string, string> = {
  still_frame: "No se detecta a nadie moviéndose: la mano y la pose casi no cambian.",
  end_card: "El cierre del video se queda quieto, como una imagen fija.",
  frozen: "Hay un tramo que no se mueve, como una foto sostenida.",
  static: "Hay un tramo con muy poco movimiento.",
  loop: "Un tramo corto se repite en bucle.",
  slideshow: "El video es una sucesión de fotos, no un plano continuo.",
  zoom: "Hay un acercamiento sobre una imagen que casi no cambia.",
  black: "Hay una pantalla negra o vacía.",
  qr_code: "Aparece un código QR que saca al usuario de TikTok Shop.",
  watermark: "Hay una marca de otra plataforma en una esquina.",
  offplatform_contact: "Hay un teléfono, un usuario o un enlace fuera de TikTok Shop.",
  aspect_change: "El centro del encuadre cambia mientras el entorno sigue quieto.",
  product_mismatch: "El producto del video no coincide con las fotos de la ficha.",
  claim_precio: "Hay un precio o un descuento en pantalla que hay que contrastar con la ficha.",
};

export interface FixItem {
  text: string;
  ranges: string[];
}

export function problemFindings(report: Pick<Report, "findings">): Finding[] {
  return report.findings
    .filter((finding) => finding.module !== "ai" && finding.type !== "presenter" && finding.type !== "loop_revision")
    .filter((finding) => finding.severity === "alto" || finding.severity === "revisar")
    .sort((left, right) => (SEVERITY_RANK[left.severity] ?? 9) - (SEVERITY_RANK[right.severity] ?? 9)
      || left.start_s - right.start_s);
}

export function plainExplanation(finding: Pick<Finding, "type" | "title" | "reason">): string {
  if (finding.type === "product_mismatch" && finding.reason.trim()) return finding.reason;
  const mapped = PLAIN[finding.type];
  if (mapped) return mapped;
  const sentence = finding.reason.split(/(?<=\.)\s/)[0]?.trim() ?? finding.title;
  if (/mad|hsv|homograf|px\/s|umbral/i.test(sentence)) return finding.title;
  return sentence;
}

export function mainReason(report: Pick<Report, "findings">): string {
  const lead = problemFindings(report)[0];
  if (!lead) return "No hay un problema grave en los controles de este video.";
  return plainExplanation(lead);
}

function fixKey(text: string): string {
  const lowered = text.toLowerCase();
  if (lowered.includes("poco movimiento")) return "poco-movimiento";
  return lowered.replace(/\d+(?:[.,]\d+)?\s*s/g, "").replace(/\s+/g, " ").trim();
}

export function fixesFor(report: Pick<Report, "findings" | "recomendaciones">): FixItem[] {
  const raw: { text: string; range?: string }[] = [];
  const stored = report.recomendaciones ?? [];
  if (stored.length > 0) {
    for (const item of stored) {
      const range = item.inicio != null && item.fin != null
        ? `${formatTime(Number(item.inicio))}–${formatTime(Number(item.fin))}`
        : undefined;
      raw.push({ text: item.texto, range });
    }
  } else {
    for (const finding of problemFindings(report)) {
      raw.push({
        text: finding.recommendation,
        range: `${formatTime(finding.start_s)}–${formatTime(finding.end_s)}`,
      });
    }
  }
  const groups = new Map<string, FixItem>();
  for (const item of raw) {
    const key = fixKey(item.text);
    const current = groups.get(key);
    if (!current) {
      groups.set(key, { text: item.text.trim(), ranges: item.range ? [item.range] : [] });
      continue;
    }
    if (item.range && !current.ranges.includes(item.range)) current.ranges.push(item.range);
  }
  return [...groups.values()];
}

const HIDDEN_CHECKS = new Set(["reloj", "fidelidad"]);

export function publishChecklist(report: Pick<Report, "checklist">) {
  return report.checklist.filter((item) => !HIDDEN_CHECKS.has(item.id));
}

export function mexicoPolicies(report: Pick<Report, "policies">): PolicyRule[] {
  return report.policies.filter((rule) => rule.market === "MX" && rule.related_evidence.length > 0);
}

export function footerDisclaimer(text: string): string {
  const cleaned = text
    .replace(/Pipeline unificado experimental[^.]*(?:\.|$)/gi, "")
    .replace(/2\.1\.1-exp/gi, "")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned || "Este informe no es una aprobación de TikTok.";
}

export function claudeTechnicalNote(report: Pick<Report, "ia_providers" | "modules">): string | null {
  const claude = report.ia_providers?.claude;
  const blob = `${claude?.status ?? ""} ${claude?.detail ?? ""} ${report.modules.ai.model_comment ?? ""}`;
  if (!/claude/i.test(blob)) return null;
  if (/404|not_found|ya no responde|claude-sonnet-4-5|model_not_found/i.test(blob)) {
    return "Claude no está disponible: el modelo configurado ya no responde. El puntaje no cambia.";
  }
  return null;
}
