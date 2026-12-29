export type Category = "riesgo_alto" | "revisar" | "sin_alertas_importantes";

export interface Evidence {
  t: number | null;
  url: string;
}

export interface Finding {
  id: string;
  module: string;
  type: string;
  severity: "alto" | "revisar" | "info";
  start_s: number;
  end_s: number;
  title: string;
  reason: string;
  recommendation: string;
  confidence: number;
  confidence_basis: string;
  metric_name: string;
  metric_value: number;
  metric_formula: string;
  metrics: Record<string, number>;
  technical_severity?: number;
  technical_severity_basis?: string;
  evidence: Evidence[];
}

export interface Segment {
  start_s: number;
  end_s: number;
  label: string;
  mad: number;
  flow_px_s: number;
}

export interface ModuleBlock {
  id: string;
  title: string;
  status: string;
  status_detail: string;
  risk_score: number | null;
  score_formula: string;
  category: Category | null;
  category_label: string | null;
  confidence: number | null;
  confidence_basis: string;
  findings: Finding[];
  notes: string[];
  segments?: Segment[];
  real_motion_s?: number;
  low_variation_s?: number;
  longest_low_variation_s?: number;
  slideshow?: boolean;
  shots?: { start_s: number; end_s: number; duration_s: number; static_ratio: number }[];
  static_ratio?: number;
  repeated_frame_ratio?: number;
  transition_count?: number;
  technical_severity_peak?: number;
  technical_severity_peak_raw?: number;
  loop_observation?: {
    start_s: number;
    end_s: number;
    duration_s: number;
    period_s: number;
    mean_hamming: number;
    entra_en_hallazgo: boolean;
    motivo_si_no_entra?: string;
  } | null;
  component_sum?: number;
  best_similarity?: number | null;
  comparison?: ProductComparison | null;
  product_url?: string | null;
  model_comment?: string | null;
  indicators?: string[];
  has_audio?: boolean;
  silence?: { segments: { start_s: number; end_s: number; duration_s: number }[]; silent_s: number; mean_volume_db: number | null; formula: string } | null;
  transcript?: { status: string; detail: string; text: string; segments: { start_s: number; end_s: number; text: string }[] };
  music?: { available: boolean; detail: string };
  ocr_fragments?: { t: number; text: string; ocr_confidence?: number; source: string }[];
}

export interface ChecklistItem {
  id: string;
  text: string;
  state: string;
}

export interface PolicyRule {
  id: string;
  title: string;
  summary: string;
  source_url: string | null;
  consulted_at: string | null;
  known_updated_at: string | null;
  certainty: string;
  market: string;
  official: boolean;
  kind: string;
  related_evidence: string[];
  fulfilled: boolean;
  manual_check: boolean;
}

export interface MetricReading {
  valor: number | null;
  estado?: string;
  detalle?: Record<string, unknown>;
  nota?: string;
  origen?: string;
  n_referencia?: number;
}

export interface IaSegment {
  inicio: number | null;
  fin: number | null;
  tipo_visual: string;
  movimiento_camara?: string;
  movimiento_persona?: string;
  movimiento_producto?: string;
  movimiento_fondo?: string;
  interaccion_persona_producto?: boolean | null;
  evidencia_visual?: string | null;
  descripcion?: string | null;
  confianza?: number | null;
  limitaciones?: string[];
}

export interface ModuleStatus {
  module: string;
  status: string;
  detail: string;
  model?: string | null;
}

export interface UnifiedRecommendation {
  codigo: string;
  texto: string;
  inicio?: number | null;
  fin?: number | null;
  fuente?: string;
  nota?: string;
}

export interface ProductComparisonPair {
  reference_id?: string;
  reference_url: string;
  reference_label: string;
  frame_url: string;
  frame_label: string;
  t: number;
  mismatch?: boolean;
  matching_reference_ids?: string[];
  matching_reference_urls?: string[];
  judges_agreed?: boolean;
  judges?: {
    id: string;
    label: string;
    ran: boolean;
    flagged: boolean;
    reason?: string;
    detail?: string;
  }[];
}

export interface ProductComparison {
  product_url?: string;
  caption?: string;
  origin_note?: string;
  reference_origin?: string;
  references?: { id: string; url: string; source_url?: string; label: string }[];
  frames?: { t: number; url: string; sharpness?: number; label: string }[];
  pairs?: ProductComparisonPair[];
  vision?: { status: string; detail: string };
}

export interface PromptCorrection {
  status: string;
  source: string;
  notice?: string;
  analisis?: string;
  prompt_corregido?: string;
  cambios?: string[];
  sin_prompt_original?: boolean;
  prompt_entrada?: string;
  char_count?: number;
  char_limit?: number;
  model?: string | null;
}

export interface Report {
  analysis_id: string;
  video_id: string;
  filename: string;
  created_at: string;
  disclaimer: string;
  category: Category;
  category_label: string;
  detector_version?: string;
  pipeline_version?: string;
  detector_tecnico?: string;
  analyzed_at?: string;
  models?: { openai?: string | null; claude?: string | null };
  modules_status?: ModuleStatus[];
  modules_executed?: string[];
  modules_pending?: { module: string; detail: string }[];
  metricas?: {
    cumplimiento_visual?: MetricReading;
    riesgo_tecnico?: MetricReading;
    confianza?: MetricReading;
    similitud_penalizados?: MetricReading;
    disclaimer?: string;
  };
  segmentos_ia?: { openai?: IaSegment[]; claude?: IaSegment[] };
  inconsistencias_modelo?: Array<Record<string, unknown>>;
  contradicciones_modelos?: Array<{ campo: string; openai: unknown; claude: unknown; status: string }>;
  recomendaciones?: UnifiedRecommendation[];
  ia_providers?: Record<string, { status: string; detail: string; model?: string | null; n_segmentos?: number }>;
  muestreo_ia?: { n_frames?: number; n_secuencias?: number; duration_s?: number; reutilizado_batch?: boolean };
  global_risk_score: number;
  global_average?: number;
  visual_severity_peak?: number;
  global_formula: string;
  global_components: Record<string, { risk_score: number; weight: number; normalized_weight: number; contribution: number }>;
  detector_confidence: number;
  confidence_formula: string;
  summary: string;
  metadata: {
    duration_s: number;
    width: number;
    height: number;
    fps: number | null;
    aspect: string;
    has_audio: boolean;
    video_codec: string;
    audio_codec: string;
    size_bytes: number;
  };
  modules: {
    visual: ModuleBlock;
    commercial: ModuleBlock;
    product?: ModuleBlock;
    ai: ModuleBlock;
    audio: ModuleBlock;
  };
  findings: Finding[];
  prompt_mejora?: string;
  prompt_entrada?: string;
  prompt_correccion?: PromptCorrection;
  checklist: ChecklistItem[];
  comprobaciones_pendientes?: { id: string; estado: string; texto: string }[];
  policies: PolicyRule[];
  limitations: string[];
  parent_video_id: string | null;
}

export interface AnalysisSummary {
  category: Category;
  category_label: string;
  global_risk_score: number;
  detector_confidence: number;
  summary: string;
}

export interface Analysis {
  id: string;
  video_id: string;
  status: string;
  progress: number;
  stage: string;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  summary: AnalysisSummary | null;
  report: Report | null;
  moderation_outcome?: string;
  moderation_note?: string;
}

export interface Thumb {
  t: number;
  url: string;
}

export interface VideoRecord {
  id: string;
  filename: string;
  parent_id: string | null;
  sha256: string;
  duration_s: number;
  width: number;
  height: number;
  fps: number | null;
  has_audio: boolean;
  video_codec: string;
  audio_codec: string;
  size_bytes: number;
  aspect: string;
  created_at: string;
  file_url: string;
  thumbnails: Thumb[];
  latest_analysis: Analysis | null;
}

export interface ReferencePhoto {
  id: string;
  source_url: string;
  preview_url: string;
  width: number;
  height: number;
  selected: boolean;
  label?: string;
}

export interface ProductGallery {
  gallery_id: string;
  product_url: string;
  source?: string;
  photos: ReferencePhoto[];
}

export interface HistoryItem {
  analysis_id: string;
  video_id: string;
  filename: string;
  parent_id: string | null;
  created_at: string;
  status: string;
  summary: AnalysisSummary | null;
  moderation_outcome?: string;
  detector_version?: string | null;
  global_risk_score?: number | null;
  visual_severity_peak?: number | null;
  detector_confidence?: number | null;
  real_motion_s?: number | null;
  longest_low_variation_s?: number | null;
  static_ratio?: number | null;
  repeated_frame_ratio?: number | null;
}

export interface SettingsPayload {
  thresholds: Record<string, number | boolean>;
  engines: Record<string, { available: boolean; detail: string; provider?: string }>;
  privacy: string;
  policy_note: string;
  costs: string;
}
