"""Pipeline multimodal Marco 2.1: extracción + proveedor (o proxy) ciego a etiquetas."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import PROJECT_ROOT, default_thresholds, get_settings
from app.dataset_eval import EVAL_DIR
from app.db import get_thresholds
from app.frame_sequences import extract_sequences, opencv_feature_proxy
from app.penalty_cases import EXPERIMENTAL_VERSION, build_penalty_registry, write_phase0
from app.providers.claude_sequence import ClaudeSequenceProvider
from app.providers.openai_sequence import OpenAISequenceProvider, sequence_provider_status
from app.version import DETECTOR_VERSION

FEATURE_BOOLS = (
    "persona_se_mueve",
    "producto_se_mueve",
    "movimiento_real",
    "fondo_estatico",
    "congelamientos_prolongados",
    "usa_fotografias",
    "slideshow",
    "loops",
    "solo_movimiento_camara",
    "interaccion_persona_producto",
    "fotos_pantalla_completa",
    "zoom_artificial",
    "transiciones_simulan_movimiento",
    "movimiento_artificial",
    "imagenes_repetidas",
)

FP_CANDIDATE = "87a92295413dc441eff85a33f4ef617f.mp4"


def experimental_root(data_dir: Path | None = None) -> Path:
    root = (data_dir or get_settings().data_dir) / "experimental"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _thresholds() -> dict:
    try:
        return get_thresholds()
    except Exception:
        return default_thresholds()


def _provider(force_experimental: bool = True):
    settings = get_settings()
    thr = _thresholds()
    allow = bool(thr.get("allow_external_ai"))
    if settings.ai_provider == "claude":
        return ClaudeSequenceProvider(allow_external=allow, experimental_flag=force_experimental)
    return OpenAISequenceProvider(allow_external=allow, experimental_flag=force_experimental)


def analyze_one(
    path: Path,
    case_id: str,
    *,
    asserted_group: str | None = None,
    force_proxy: bool = False,
    data_dir: Path | None = None,
) -> dict:
    """Analiza un MP4. asserted_group se guarda fuera del prompt (nunca se envía a la IA)."""
    before = default_thresholds()
    root = experimental_root(data_dir)
    frames_dir = root / "frames" / case_id
    usage_dir = root / "usage"
    plan = extract_sequences(path, frames_dir, base_fps=2.0, settings=_thresholds())
    status = sequence_provider_status(
        bool(_thresholds().get("allow_external_ai")),
        experimental_flag=True,
    )
    multimodal = None
    usage = None
    mode = "opencv_proxy"
    if not force_proxy and status["available"]:
        provider = _provider(force_experimental=True)
        result = provider.analyze_sequences(plan.get("secuencias") or [], usage_path=usage_dir / f"{case_id}.json")
        multimodal = result.get("resultado")
        usage = result.get("usage")
        mode = result.get("status") if result.get("status") == "ok" else f"fallback_{result.get('status')}"
        if result.get("status") != "ok" or not multimodal:
            multimodal = opencv_feature_proxy(plan)
            mode = f"opencv_proxy_after_{result.get('status')}"
    else:
        multimodal = opencv_feature_proxy(plan)
        mode = "opencv_proxy" if not status["available"] else "opencv_proxy_forced"
    features = _normalize_features(multimodal, plan)
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "case_id": case_id,
        "archivo": path.name,
        "ruta": str(path),
        # asserted_group is metadata for later comparison; never passed into prompts.
        "asserted_group_meta": asserted_group,
        "modo_analisis": mode,
        "proveedor_status": status,
        "frames_index": str(frames_dir / "index.json"),
        "n_frames": plan.get("n_frames"),
        "duration_s": plan.get("duration_s"),
        "motion_summary": plan.get("motion_summary"),
        "findings_motion": plan.get("findings"),
        "loop_observation": plan.get("loop_observation"),
        "features": features,
        "multimodal_raw": multimodal,
        "usage": usage,
        "nota_ceguera": (
            "El proveedor no recibió carpeta TRUE/FALSE ni resultado TikTok. "
            "asserted_group_meta solo se usa en agregados posteriores."
        ),
    }
    assert default_thresholds() == before
    out = root / "analyses" / f"{case_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _normalize_features(raw: dict | None, plan: dict) -> dict:
    raw = raw or {}
    motion = plan.get("motion_summary") or {}
    duration = float(plan.get("duration_s") or 0) or 1.0
    quiet = float(
        raw.get("tramo_quieto_max_s")
        if raw.get("tramo_quieto_max_s") is not None
        else motion.get("longest_low_variation_s") or 0
    )
    real = float(
        raw.get("duracion_dinamica_s")
        if raw.get("duracion_dinamica_s") is not None
        else motion.get("real_motion_s") or 0
    )
    out = {key: raw.get(key) for key in FEATURE_BOOLS}
    out["duracion_dinamica_s"] = round(real, 3)
    out["proporcion_dinamica"] = round(
        float(raw["proporcion_dinamica"]) if raw.get("proporcion_dinamica") is not None else real / duration,
        4,
    )
    out["tramo_quieto_max_s"] = round(quiet, 3)
    out["riesgo_tecnico"] = motion.get("risk_score")
    out["gravedad_tecnica"] = motion.get("technical_severity_peak")
    out["confianza_global"] = raw.get("confianza_global")
    if out["confianza_global"] is None:
        out["confianza_global"] = 0.55 if (raw.get("proveedor") == "opencv_proxy") else 0.7
    out["hallazgos"] = raw.get("hallazgos") or []
    return out


def run_phase_a(*, force_proxy: bool = True, data_dir: Path | None = None) -> dict:
    write_phase0()
    registry = build_penalty_registry()
    results = []
    for case in registry["casos"]:
        if case["estado"] != "disponible" or not case.get("ruta_relativa"):
            results.append(
                {
                    "id_tiktok": case["id_tiktok"],
                    "estado": "sin_video_fuente",
                    "analisis": None,
                }
            )
            continue
        path = PROJECT_ROOT / case["ruta_relativa"]
        analysis = analyze_one(
            path,
            case["id_tiktok"],
            asserted_group="penalizado_afirmado",
            force_proxy=force_proxy,
            data_dir=data_dir,
        )
        results.append({"id_tiktok": case["id_tiktok"], "estado": "analizado", "analisis": analysis})
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "fase": "A",
        "nota": "Solo los 5 MP4 disponibles. Los 2 sin fuente no se analizan.",
        "resultados": results,
    }
    (EVAL_DIR / "marco21_hallazgos_penalizados.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def run_phase_b(*, force_proxy: bool = True, data_dir: Path | None = None) -> dict:
    true_dir = PROJECT_ROOT / "TRUE" / "True"
    results = []
    special = None
    for path in sorted(true_dir.glob("*.mp4")):
        analysis = analyze_one(
            path,
            path.stem,
            asserted_group="aprobado_afirmado",
            force_proxy=force_proxy,
            data_dir=data_dir,
        )
        entry = {"archivo": path.name, "analisis": analysis}
        if path.name == FP_CANDIDATE:
            special = {
                "archivo": path.name,
                "nota": (
                    "Falso positivo candidato del motor 2.0.0: riesgo técnico ~46.95 y "
                    "tramo quieto ~1.878 s. Contrastar hallazgos multimodales vs métrica técnica."
                ),
                "motion_summary": analysis.get("motion_summary"),
                "features": analysis.get("features"),
                "comparacion_tecnica": {
                    "riesgo_tecnico": (analysis.get("motion_summary") or {}).get("risk_score"),
                    "tramo_quieto_max_s": (analysis.get("features") or {}).get("tramo_quieto_max_s"),
                    "slideshow": (analysis.get("features") or {}).get("slideshow"),
                    "loops": (analysis.get("features") or {}).get("loops"),
                },
            }
            entry["caso_especial_fp"] = special
        results.append(entry)
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "fase": "B",
        "nota": "13 TRUE con el mismo extractor/prompt/schema. La IA no recibe carpeta ni resultado.",
        "caso_especial_87a922": special,
        "resultados": results,
    }
    (EVAL_DIR / "marco21_hallazgos_aprobados.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload
