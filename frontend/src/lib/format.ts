export function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00.0";
  const minutes = Math.floor(seconds / 60);
  const rest = seconds - minutes * 60;
  const whole = Math.floor(rest);
  const tenth = Math.round((rest - whole) * 10);
  const fixedTenth = tenth === 10 ? 0 : tenth;
  const fixedWhole = tenth === 10 ? whole + 1 : whole;
  return `${minutes}:${String(fixedWhole).padStart(2, "0")}.${fixedTenth}`;
}

export function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds - minutes * 60);
  if (minutes <= 0) return `${rest} s`;
  return `${minutes} min ${rest} s`;
}

const CATEGORIES: Record<string, string> = {
  riesgo_alto: "Riesgo alto",
  revisar: "Revisar",
  sin_alertas_importantes: "Sin alertas importantes",
};

export type SafetyBand = "bajo" | "revisar" | "alto";

export interface SafetyVerdict {
  safety: number;
  band: SafetyBand;
  label: "Bajo riesgo" | "Revisar" | "Riesgo alto";
}

/** Seguridad = 100 − riesgo. Verde >= 80, ámbar desde 50 y menor que 80, rojo por debajo de 50. */
export function safetyVerdict(globalRisk: number): SafetyVerdict {
  const safety = Math.round((100 - globalRisk) * 100) / 100;
  if (safety >= 80) return { safety, band: "bajo", label: "Bajo riesgo" };
  if (safety >= 50) return { safety, band: "revisar", label: "Revisar" };
  return { safety, band: "alto", label: "Riesgo alto" };
}

export function categoryLabel(category: string | null | undefined): string {
  if (!category) return "No evaluado";
  return CATEGORIES[category] ?? category;
}

const SEGMENTS: Record<string, string> = {
  frozen: "Congelado",
  static: "Casi estático",
  zoom: "Zoom digital",
  black: "Negro",
  cut: "Corte",
  motion: "Movimiento",
  loop: "Bucle",
};

export function segmentLabel(label: string): string {
  return SEGMENTS[label] ?? label;
}

const FINDINGS: Record<string, string> = {
  frozen: "Fotograma congelado",
  static: "Variación casi nula",
  zoom: "Zoom digital",
  black: "Pantalla negra",
  end_card: "Pantalla final",
  slideshow: "Presentación de fotos",
  loop: "Bucle",
  aspect_change: "Cambio de aspecto",
  typo: "Error de texto",
  no_audio: "Sin audio",
  silence: "Silencio",
  similarity_low: "Poca similitud con la foto",
  product_mismatch: "El producto no coincide con la ficha",
  ai_hint: "Indicio visual",
};

export function findingLabel(type: string): string {
  if (type.startsWith("claim_")) return "Afirmación a verificar";
  return FINDINGS[type] ?? type;
}

const OUTCOMES: Record<string, string> = {
  pendiente: "Pendiente",
  sancionado: "Sancionado, anotado a mano",
  sin_sancion_conocida: "Sin sanción conocida",
  aceptado: "Aceptado, indicado por el usuario",
};

export function outcomeLabel(outcome: string | null | undefined): string {
  if (!outcome) return OUTCOMES.pendiente;
  return OUTCOMES[outcome] ?? outcome;
}

export function approvalLanguage(text: string): boolean {
  const lowered = text.toLowerCase();
  return lowered.includes("aprobado por tiktok") || lowered.includes("libre de infracciones");
}
