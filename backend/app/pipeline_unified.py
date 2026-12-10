"""Pipeline unificado Video: técnico 2.0.0 + IA segmentada 2.1.1-exp.

No reutiliza analyses batch antiguos como análisis nuevos.
No cambia umbrales de producción ni DETECTOR_VERSION.
No predice aprobación/sanción de TikTok.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.config import default_thresholds, get_settings
from app.dataset_eval import EVAL_DIR
from app.frame_sequences import extract_sequences
from app.marco21_index import four_readings
from app.marco21_v211 import (
    EXPERIMENTAL_VERSION_V211,
    structured_from_raw,
)
from app.pipeline import run_analysis
from app.providers.claude_sequence import ClaudeSequenceProvider, claude_provider_status
from app.providers.openai_sequence import OpenAISequenceProvider, sequence_provider_status
from app.version import DETECTOR_VERSION

log = logging.getLogger("marco.unified")

ProgressFn = Callable[[float, str], None]


def _module_status(name: str, status: str, detail: str, **extra: Any) -> dict:
    row = {"module": name, "status": status, "detail": detail}
    row.update(extra)
    return row


def _features_from_structured(structured: dict | None, motion_summary: dict | None) -> dict:
    """Deriva features legacy para four_readings a partir de segmentos tipados."""
    structured = structured or {}
    motion_summary = motion_summary or {}
    segments = structured.get("segmentos") or []
    globals_ = structured.get("globals_legacy") or {}
    tipos = [s.get("tipo_visual") for s in segments]
    features = {
        "slideshow": any(t == "diapositiva" for t in tipos) or globals_.get("slideshow"),
        "usa_fotografias": any(t == "foto_estatica" for t in tipos) or globals_.get("usa_fotografias"),
        "congelamientos_prolongados": any(t == "video_congelado" for t in tipos)
        or globals_.get("congelamientos_prolongados"),
        "loops": globals_.get("loops"),
        "fondo_estatico": globals_.get("fondo_estatico"),
        "fotos_pantalla_completa": any(t == "foto_estatica" for t in tipos),
        "transiciones_simulan_movimiento": any(t == "zoom_sobre_foto" for t in tipos),
        "zoom_artificial": any(t == "zoom_sobre_foto" for t in tipos),
        "movimiento_real": any(t == "video_real" for t in tipos) or globals_.get("movimiento_real"),
        "persona_se_mueve": any(
            (s.get("movimiento_persona") or "") in {"leve", "medio", "alto"} for s in segments
        )
        if segments
        else globals_.get("persona_se_mueve"),
        "producto_se_mueve": any(
            (s.get("movimiento_producto") or "") in {"leve", "medio", "alto"} for s in segments
        )
        if segments
        else globals_.get("producto_se_mueve"),
        "interaccion_persona_producto": any(s.get("interaccion_persona_producto") is True for s in segments)
        if segments
        else globals_.get("interaccion_persona_producto"),
        "tramo_quieto_max_s": motion_summary.get("longest_low_variation_s"),
        "riesgo_tecnico": motion_summary.get("risk_score"),
        "gravedad_tecnica": motion_summary.get("technical_severity_peak"),
        "proporcion_dinamica": None,
        "confianza_global": None,
    }
    informe = structured.get("informe_fenomenos") or {}
    confs = [s.get("confianza") for s in segments if s.get("confianza") is not None]
    if confs:
        features["confianza_global"] = sum(float(c) for c in confs) / len(confs)
    elif globals_.get("presentacion_reloj"):
        features["confianza_global"] = 0.7
    # duración dinámica aproximada
    dyn = 0.0
    for s in segments:
        if s.get("tipo_visual") == "video_real":
            try:
                inicio = float(s["inicio"]) if s.get("inicio") is not None else None
                fin = float(s["fin"]) if s.get("fin") is not None else None
                if inicio is not None and fin is not None and fin >= inicio:
                    dyn += fin - inicio
            except (TypeError, ValueError):
                pass
    duration = motion_summary.get("duration_s")
    if duration and float(duration) > 0:
        features["proporcion_dinamica"] = round(dyn / float(duration), 4)
        features["duracion_dinamica_s"] = round(dyn, 3)
    # Prefer explicit globals when structured empty
    for key in ("slideshow", "usa_fotografias", "movimiento_real", "persona_se_mueve", "producto_se_mueve"):
        if features.get(key) is None and key in globals_:
            features[key] = globals_.get(key)
    _ = informe  # reserved for future fenomenos-weighted compliance
    return features


def effective_motion_summary(plan_summary: dict | None, report: dict, duration_s: float | None = None) -> dict:
    """Riesgo técnico unificado = riesgo visual que ya entró al global."""
    summary = dict(plan_summary or {})
    visual = (report.get("modules") or {}).get("visual") or {}
    if visual.get("risk_score") is not None:
        summary["risk_score"] = visual["risk_score"]
    elif not summary.get("risk_score"):
        summary["risk_score"] = report.get("global_risk_score")
    if report.get("visual_severity_peak") is not None:
        summary["technical_severity_peak"] = report.get("visual_severity_peak")
    elif visual.get("technical_severity_peak") is not None:
        summary["technical_severity_peak"] = visual.get("technical_severity_peak")
    raw = visual.get("technical_severity_peak_raw")
    if raw is not None:
        summary["gravedad_pixeles_nota"] = raw
    part = visual.get("participation") or {}
    summary["discount_static_peak"] = bool(part.get("real_presenter_motion") or part.get("discount_static_peak"))
    if summary.get("duration_s") is None:
        summary["duration_s"] = duration_s or (report.get("metadata") or {}).get("duration_s")
    if summary.get("real_motion_s") is None:
        summary["real_motion_s"] = visual.get("real_motion_s")
    if summary.get("longest_low_variation_s") is None:
        summary["longest_low_variation_s"] = visual.get("longest_low_variation_s")
    return summary


def align_features_with_presenter(features: dict, summary: dict) -> dict:
    """Si el presentador se mueve, el cierre quieto no baja el cumplimiento visual."""
    if not summary.get("discount_static_peak"):
        return features
    aligned = dict(features)
    aligned["persona_se_mueve"] = True
    aligned["movimiento_real"] = True
    aligned["producto_se_mueve"] = True
    aligned["interaccion_persona_producto"] = True
    slideshow = bool(summary.get("slideshow"))
    aligned["slideshow"] = slideshow
    aligned["usa_fotografias"] = slideshow
    aligned["congelamientos_prolongados"] = False
    aligned["loops"] = False
    return aligned


def _load_penalized_profiles_readonly() -> list[dict]:
    """Perfiles de referencia solo-lectura (no son el análisis del video subido)."""
    profiles: list[dict] = []
    # Prefer derived v211 Claude profiles for penalized cases
    settings = get_settings()
    v211 = settings.data_dir / "experimental" / "ia" / "analyses_v211" / "claude"
    if v211.is_dir():
        for path in sorted(v211.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if payload.get("asserted_group_meta") != "penalizado_afirmado":
                continue
            structured = payload.get("structured") or {}
            features = _features_from_structured(structured, {})
            # Enrich quiet duration from original motion if present
            features["tramo_quieto_max_s"] = features.get("tramo_quieto_max_s")
            profiles.append({"features": features, "case_id": path.stem, "source": "analyses_v211"})
    if profiles:
        return profiles
    # Fallback: perfil OpenAI batch (legacy bools)
    legacy = EVAL_DIR / "marco21_ia_perfil_penalizados.json"
    if legacy.is_file():
        try:
            data = json.loads(legacy.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        for item in data.get("resultados") or []:
            analysis = item.get("analisis") or {}
            feats = analysis.get("features")
            if feats:
                profiles.append({"features": feats, "case_id": item.get("id_tiktok"), "source": "perfil_penalizados"})
    return profiles


def _run_provider(
    provider_name: str,
    sequences: list[dict],
    usage_path: Path,
    *,
    allow_external: bool,
) -> dict:
    if provider_name == "claude":
        status = claude_provider_status(allow_external, experimental_flag=True)
        provider = ClaudeSequenceProvider(allow_external=allow_external, experimental_flag=True)
    else:
        status = sequence_provider_status(allow_external, experimental_flag=True)
        provider = OpenAISequenceProvider(allow_external=allow_external, experimental_flag=True)
    if not status["available"]:
        return {
            "status": "pendiente",
            "provider": provider_name,
            "detail": status["detail"],
            "raw": None,
            "usage": None,
            "model": status.get("model"),
        }
    usage_path.parent.mkdir(parents=True, exist_ok=True)
    result = provider.analyze_sequences(sequences, usage_path=usage_path)
    if result.get("status") != "ok" or not result.get("resultado"):
        return {
            "status": "error",
            "provider": provider_name,
            "detail": result.get("detail") or "Proveedor no devolvió resultado",
            "raw": None,
            "usage": result.get("usage"),
            "model": status.get("model"),
        }
    return {
        "status": "ejecutado",
        "provider": provider_name,
        "detail": status.get("detail") or "OK",
        "raw": result["resultado"],
        "usage": result.get("usage"),
        "model": status.get("model"),
    }


def build_unified_recommendations(
    report: dict,
    providers: dict[str, dict],
) -> list[dict]:
    """Recomendaciones concretas. No son umbrales de sanción ni predicción TikTok."""
    recs: list[dict] = []
    seen: set[str] = set()

    def add(codigo: str, texto: str, inicio=None, fin=None, fuente: str = "") -> None:
        key = f"{codigo}:{inicio}:{fin}:{texto[:80]}"
        if key in seen:
            return
        seen.add(key)
        recs.append(
            {
                "codigo": codigo,
                "texto": texto,
                "inicio": inicio,
                "fin": fin,
                "fuente": fuente,
                "nota": "Sugerencia de corrección del video. No es probabilidad de sanción TikTok.",
            }
        )

    for finding in report.get("findings") or []:
        if finding.get("severity") not in {"alto", "revisar"}:
            continue
        text = finding.get("recommendation") or finding.get("reason")
        if text:
            add(
                f"tecnico_{finding.get('type')}",
                str(text),
                finding.get("start_s"),
                finding.get("end_s"),
                "motor_2.0.0",
            )

    for pname, pdata in providers.items():
        structured = pdata.get("structured") or {}
        informe = structured.get("informe_fenomenos") or {}
        for fen in informe.get("fenomenos_encontrados") or []:
            name = fen.get("fenomeno")
            for ts in fen.get("timestamps_originales") or []:
                inicio, fin = ts.get("inicio"), ts.get("fin")
                if name == "fotografia_fija":
                    add(
                        "sustituir_foto_estatica",
                        f"Sustituir el tramo {inicio}–{fin} s (fotografía fija) por un plano "
                        "con movimiento físico de la muñeca o del reloj.",
                        inicio,
                        fin,
                        pname,
                    )
                elif name == "diapositivas":
                    add(
                        "evitar_diapositivas",
                        f"Evitar la secuencia de diapositivas {inicio}–{fin} s; graba el producto en video continuo.",
                        inicio,
                        fin,
                        pname,
                    )
                elif name == "congelamientos":
                    add(
                        "evitar_congelamiento",
                        f"Eliminar el fotograma congelado {inicio}–{fin} s o acortarlo y añadir movimiento real.",
                        inicio,
                        fin,
                        pname,
                    )
                elif name == "zoom_sobre_foto" or name == "plano_real_poco_movimiento":
                    add(
                        "aumentar_movimiento",
                        f"En {inicio}–{fin} s hay poco movimiento útil; añade interacción persona-producto "
                        "sin simularlo solo con zoom o cortes.",
                        inicio,
                        fin,
                        pname,
                    )
        for issue in structured.get("inconsistencias_modelo") or []:
            add(
                "revisar_inconsistencia_modelo",
                f"Revisar tramo {issue.get('inicio')}–{issue.get('fin')} s: {issue.get('detalle')}",
                issue.get("inicio"),
                issue.get("fin"),
                f"{pname}_coherencia",
            )

    if not recs:
        add(
            "sin_acciones_prioritarias",
            "No hay correcciones prioritarias a partir de los módulos ejecutados. "
            "Revisa el informe técnico y la evidencia visual antes de publicar.",
            fuente="unificado",
        )
    return recs


def _field_disagreements(oa_feats: dict, cl_feats: dict) -> list[dict]:
    keys = (
        "slideshow",
        "usa_fotografias",
        "congelamientos_prolongados",
        "movimiento_real",
        "persona_se_mueve",
        "producto_se_mueve",
        "interaccion_persona_producto",
        "zoom_artificial",
    )
    diffs = []
    for key in keys:
        a, b = oa_feats.get(key), cl_feats.get(key)
        if a is None and b is None:
            continue
        if a is None or b is None:
            diffs.append({"campo": key, "openai": a, "claude": b, "status": "unknown_pair"})
        elif bool(a) != bool(b):
            diffs.append({"campo": key, "openai": a, "claude": b, "status": "disagree"})
    return diffs


def run_unified_analysis(
    video: dict,
    analysis_id: str,
    video_path: Path,
    reference_paths: list[tuple[str, Path]],
    evidence_dir: Path,
    settings: dict,
    progress: ProgressFn,
    *,
    openai_provider=None,
    claude_provider=None,
    skip_ia: bool = False,
) -> dict:
    """Análisis completo: técnico 2.0.0 + IA 2.1.1-exp opcional. Siempre analysis_id nuevo."""
    before_thresholds = dict(default_thresholds())
    modules_status: list[dict] = []
    analyzed_at = datetime.now(timezone.utc).isoformat()

    progress(0.05, "Análisis técnico 2.0.0 (OpenCV / FFmpeg)")
    report = run_analysis(
        video,
        analysis_id,
        video_path,
        reference_paths,
        evidence_dir,
        settings,
        progress,
    )
    modules_status.append(
        _module_status("tecnico_opencv_ffmpeg", "ejecutado", "Motor visual/audio/OCR/producto 2.0.0")
    )
    modules_status.append(_module_status("ocr_tesseract", "ejecutado", "Incluido en bloque comercial"))
    modules_status.append(_module_status("audio_ffmpeg", "ejecutado", "Silencio / transcripción según ajustes"))
    modules_status.append(_module_status("producto_hsv", "ejecutado", "Comparación con fotos de referencia"))

    # Fresh multimodal sampling — never reuse batch experimental analyses
    progress(0.78, "Extrayendo secuencias frescas para IA (nuevo muestreo)")
    ia_frames_dir = evidence_dir.parent / "ia_frames"
    ia_frames_dir.mkdir(parents=True, exist_ok=True)
    # Guard against accidental reuse of batch paths
    forbidden = ("experimental/ia/analyses", "analyses_v211", "archivo_opencv_proxy")
    ia_str = str(ia_frames_dir.resolve())
    if any(token in ia_str for token in forbidden):
        raise RuntimeError(f"Ruta de frames unificados inválida (reuso prohibido): {ia_frames_dir}")

    plan = extract_sequences(video_path, ia_frames_dir, base_fps=2.0, settings=settings)
    modules_status.append(
        _module_status(
            "muestreo_ia",
            "ejecutado",
            f"Nuevo muestreo: {plan.get('n_frames')} frames, {len(plan.get('secuencias') or [])} ventanas",
            n_frames=plan.get("n_frames"),
            n_secuencias=len(plan.get("secuencias") or []),
            path=str(ia_frames_dir),
        )
    )

    allow_ai = bool(settings.get("allow_external_ai"))
    providers_out: dict[str, dict] = {}
    models: dict[str, Any] = {"openai": None, "claude": None}

    def attach_provider(name: str, result: dict, duration_s: float | None) -> None:
        raw = result.get("raw")
        structured = None
        if raw and result.get("status") == "ejecutado":
            structured = structured_from_raw(raw, duration_s=duration_s)
            # Persist provider raw under this analysis only (not batch tree)
            out = evidence_dir.parent / "ia" / f"{name}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                json.dumps(
                    {
                        "analysis_id": analysis_id,
                        "provider": name,
                        "raw": raw,
                        "structured": structured,
                        "usage": result.get("usage"),
                        "model": result.get("model"),
                        "analyzed_at": analyzed_at,
                        "nota": "Respuesta de esta corrida unificada. No es un análisis batch experimental.",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        providers_out[name] = {
            "status": result["status"],
            "detail": result["detail"],
            "model": result.get("model"),
            "usage": result.get("usage"),
            "structured": structured,
            "globals_legacy": (structured or {}).get("globals_legacy"),
            "inconsistencias_modelo": (structured or {}).get("inconsistencias_modelo") or [],
            "segmentos": (structured or {}).get("segmentos") or [],
        }
        models[name] = result.get("model")
        modules_status.append(
            _module_status(
                f"ia_{name}",
                result["status"],
                result["detail"],
                model=result.get("model"),
            )
        )

    duration_s = float(plan.get("duration_s") or report.get("metadata", {}).get("duration_s") or 0) or None
    sequences = plan.get("secuencias") or []

    if skip_ia or not allow_ai:
        reason = (
            "skip_ia en prueba"
            if skip_ia
            else "allow_external_ai apagado en Ajustes. Actívalo para enviar fotogramas a OpenAI/Claude."
        )
        for name in ("openai", "claude"):
            providers_out[name] = {
                "status": "pendiente",
                "detail": reason,
                "model": None,
                "usage": None,
                "structured": None,
                "segmentos": [],
                "inconsistencias_modelo": [],
            }
            modules_status.append(_module_status(f"ia_{name}", "pendiente", reason))
    else:
        progress(0.84, "Análisis visual OpenAI (secuencia fresca)")
        if openai_provider is not None:
            # Test injection: provider with analyze_sequences
            usage_path = evidence_dir.parent / "ia" / "usage_openai.json"
            usage_path.parent.mkdir(parents=True, exist_ok=True)
            injected = openai_provider.analyze_sequences(sequences, usage_path=usage_path)
            if injected.get("status") == "ok" and injected.get("resultado"):
                oa_result = {
                    "status": "ejecutado",
                    "provider": "openai",
                    "detail": "Proveedor inyectado (test/mock)",
                    "raw": injected["resultado"],
                    "usage": injected.get("usage"),
                    "model": getattr(openai_provider, "model", "mock-openai"),
                }
            else:
                oa_result = {
                    "status": injected.get("status") or "error",
                    "provider": "openai",
                    "detail": injected.get("detail") or "Mock OpenAI sin resultado",
                    "raw": None,
                    "usage": injected.get("usage"),
                    "model": getattr(openai_provider, "model", "mock-openai"),
                }
        else:
            oa_result = _run_provider(
                "openai",
                sequences,
                evidence_dir.parent / "ia" / "usage_openai.json",
                allow_external=True,
            )
        attach_provider("openai", oa_result, duration_s)

        progress(0.9, "Análisis visual Claude (misma secuencia)")
        if claude_provider is not None:
            usage_path = evidence_dir.parent / "ia" / "usage_claude.json"
            injected = claude_provider.analyze_sequences(sequences, usage_path=usage_path)
            if injected.get("status") == "ok" and injected.get("resultado"):
                cl_result = {
                    "status": "ejecutado",
                    "provider": "claude",
                    "detail": "Proveedor inyectado (test/mock)",
                    "raw": injected["resultado"],
                    "usage": injected.get("usage"),
                    "model": getattr(claude_provider, "model", "mock-claude"),
                }
            else:
                cl_result = {
                    "status": injected.get("status") or "error",
                    "provider": "claude",
                    "detail": injected.get("detail") or "Mock Claude sin resultado",
                    "raw": None,
                    "usage": injected.get("usage"),
                    "model": getattr(claude_provider, "model", "mock-claude"),
                }
        else:
            cl_result = _run_provider(
                "claude",
                sequences,
                evidence_dir.parent / "ia" / "usage_claude.json",
                allow_external=True,
            )
        attach_provider("claude", cl_result, duration_s)

    # El muestreo guarda el pico de píxeles. El informe ya aplicó el ajuste del
    # presentador: las métricas unificadas usan ese mismo riesgo efectivo.
    motion_summary = effective_motion_summary(plan.get("motion_summary") or {}, report, duration_s)

    # Primary features: openai if structured else claude
    primary_structured = None
    if (providers_out.get("openai") or {}).get("structured"):
        primary_structured = providers_out["openai"]["structured"]
    elif (providers_out.get("claude") or {}).get("structured"):
        primary_structured = providers_out["claude"]["structured"]

    features = align_features_with_presenter(
        _features_from_structured(primary_structured, motion_summary),
        motion_summary,
    )
    # Blend detector confidence from technical report when IA missing
    if features.get("confianza_global") is None:
        features["confianza_global"] = float(report.get("detector_confidence") or 0.5)

    oa_feats = _features_from_structured((providers_out.get("openai") or {}).get("structured"), motion_summary)
    cl_feats = _features_from_structured((providers_out.get("claude") or {}).get("structured"), motion_summary)
    disagreements = []
    if (providers_out.get("openai") or {}).get("status") == "ejecutado" and (
        providers_out.get("claude") or {}
    ).get("status") == "ejecutado":
        disagreements = _field_disagreements(oa_feats, cl_feats)

    readings = four_readings(
        {"features": features, "motion_summary": motion_summary, "modo_analisis": "unificado_2.1.1"},
        penalized_profiles=_load_penalized_profiles_readonly(),
    )

    metricas = {
        "cumplimiento_visual": readings.get("A_cumplimiento_visual"),
        "riesgo_tecnico": readings.get("B_riesgo_tecnico"),
        "confianza": readings.get("C_confianza_analisis"),
        "similitud_penalizados": readings.get("D_similitud_penalizados"),
        "disclaimer": (
            "Cuatro métricas separadas. Ninguna es probabilidad de aprobación ni de sanción de TikTok. "
            "La similitud usa perfiles locales de referencia (solo lectura), no un dictamen oficial."
        ),
    }

    segmentos_ia = {
        "openai": (providers_out.get("openai") or {}).get("segmentos") or [],
        "claude": (providers_out.get("claude") or {}).get("segmentos") or [],
    }
    inconsistencias = []
    for pname, pdata in providers_out.items():
        for issue in pdata.get("inconsistencias_modelo") or []:
            inconsistencias.append({"provider": pname, **issue})

    recomendaciones = build_unified_recommendations(report, providers_out)

    # Threshold integrity check
    after = default_thresholds()
    if after != before_thresholds:
        log.error("Los umbrales por defecto cambiaron durante el análisis unificado")

    report["pipeline_version"] = EXPERIMENTAL_VERSION_V211
    report["detector_tecnico"] = DETECTOR_VERSION
    report["detector_version"] = DETECTOR_VERSION  # keep production stamp on technical core
    report["analyzed_at"] = analyzed_at
    report["models"] = models
    report["modules_status"] = modules_status
    report["modules_executed"] = [m["module"] for m in modules_status if m["status"] == "ejecutado"]
    report["modules_pending"] = [
        {"module": m["module"], "detail": m["detail"]}
        for m in modules_status
        if m["status"] == "pendiente"
    ]
    report["metricas"] = metricas
    report["segmentos_ia"] = segmentos_ia
    report["inconsistencias_modelo"] = inconsistencias
    report["contradicciones_modelos"] = disagreements
    report["recomendaciones"] = recomendaciones
    report["ia_providers"] = {
        name: {
            "status": pdata.get("status"),
            "detail": pdata.get("detail"),
            "model": pdata.get("model"),
            "usage": pdata.get("usage"),
            "n_segmentos": len(pdata.get("segmentos") or []),
            "n_inconsistencias": len(pdata.get("inconsistencias_modelo") or []),
        }
        for name, pdata in providers_out.items()
    }
    report["muestreo_ia"] = {
        "n_frames": plan.get("n_frames"),
        "n_secuencias": len(sequences),
        "duration_s": plan.get("duration_s"),
        "base_fps": 2.0,
        "path": str(ia_frames_dir),
        "reutilizado_batch": False,
    }
    report["four_readings"] = readings
    report["disclaimer"] = (
        (report.get("disclaimer") or "")
        + " Pipeline unificado experimental 2.1.1-exp sobre motor técnico 2.0.0. "
        "Ningún score es probabilidad de aprobación o sanción de TikTok."
    )
    report["limitations"] = list(report.get("limitations") or []) + [
        "El bloque IA multimodal solo corre si allow_external_ai está activo y hay claves.",
        "Los frames IA se extrajeron de nuevo para este analysis_id; no se reutilizó el batch experimental.",
        "Similitud con penalizados = patrón local de referencia, no dictamen TikTok.",
        f"pipeline_version={EXPERIMENTAL_VERSION_V211}; detector_tecnico={DETECTOR_VERSION}.",
    ]

    progress(0.98, "Cerrando informe unificado")
    log.info(
        "Unificado OK analysis=%s tech=%s oa=%s cl=%s",
        analysis_id,
        DETECTOR_VERSION,
        (providers_out.get("openai") or {}).get("status"),
        (providers_out.get("claude") or {}).get("status"),
    )
    return report
