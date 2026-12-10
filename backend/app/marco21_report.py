"""Informe visual experimental 2.1.1-exp. No modifica el informe 2.0.0."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import get_settings
from app.dataset_eval import EVAL_DIR
from app.marco21_analysis import experimental_root
from app.marco21_index import four_readings
from app.penalty_cases import EXPERIMENTAL_VERSION, build_penalty_registry
from app.version import DETECTOR_VERSION


def _load_analysis(case_id: str, data_dir: Path | None = None) -> dict | None:
    """Prefiere análisis IA multimodal; no usa opencv_proxy archivado como evidencia IA."""
    from app.marco21_ia import ia_root

    root = ia_root(data_dir)
    for provider in ("openai", "claude"):
        path = root / "analyses" / provider / f"{case_id}.json"
        if path.is_file():
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("modo_analisis") in {"openai", "claude"} and payload.get("usage"):
                return payload
    # Legacy path only if explicitly multimodal (never opencv_proxy).
    path = experimental_root(data_dir) / "analyses" / f"{case_id}.json"
    if path.is_file():
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("modo_analisis") in {"openai", "claude"} and payload.get("usage"):
            return payload
    return None


def _penalized_profiles() -> list[dict]:
    for name in ("marco21_ia_perfil_penalizados.json", "marco21_hallazgos_penalizados.json"):
        path = EVAL_DIR / name
        if not path.is_file():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if "opencv" in (payload.get("nota") or "").lower() and "ia" not in name:
            continue
        profiles = []
        for item in payload.get("resultados") or []:
            analysis = item.get("analisis")
            if not analysis or not analysis.get("features"):
                continue
            if analysis.get("modo_analisis") == "opencv_proxy":
                continue
            profiles.append({"features": analysis["features"], "id": analysis.get("case_id")})
        if profiles:
            return profiles
    return []


def _tiktok_meta(case_id: str) -> dict | None:
    registry = build_penalty_registry()
    for case in registry["casos"]:
        if case["id_tiktok"] == case_id:
            return {
                "id_tiktok": case["id_tiktok"],
                "fecha_cdmx": case.get("fecha_cdmx"),
                "producto": case.get("producto"),
                "descripcion_aviso": case.get("descripcion_aviso"),
                "penalizacion_puntos": case.get("penalizacion_puntos"),
                "efectos": case.get("efectos"),
                "nivel_evidencia": case.get("nivel_evidencia"),
                "estado": case.get("estado"),
                "resultado_tiktok_afirmado": "penalizado" if case["estado"] in {"disponible", "sin_video_fuente"} else None,
            }
    # TRUE files have no TikTok penalty notice in this registry.
    return {
        "id_tiktok": None,
        "resultado_tiktok_afirmado": "aprobado_afirmado_carpeta_TRUE",
        "nota": "Etiqueta de carpeta TRUE afirmada por el usuario; no es dictamen TikTok.",
    }


def build_experimental_report(case_id: str, data_dir: Path | None = None) -> dict:
    analysis = _load_analysis(case_id, data_dir)
    if not analysis:
        raise FileNotFoundError(f"No hay análisis experimental para {case_id}")
    profiles = _penalized_profiles()
    # Exclude self from similarity reference when the case is a penalized one.
    ref = [item for item in profiles if item.get("id") != case_id]
    readings = four_readings(analysis, ref or profiles)
    frames = []
    index_path = Path(analysis.get("frames_index") or "")
    if index_path.is_file():
        index = json.loads(index_path.read_text(encoding="utf-8"))
        for frame in index.get("frames") or []:
            frames.append(
                {
                    "t": frame.get("t"),
                    "path": frame.get("path"),
                    "url": f"/api/experimental/frames/{case_id}/{Path(frame['path']).name}",
                }
            )
    features = analysis.get("features") or {}
    recommendations = _edit_recommendations(features, analysis)
    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "case_id": case_id,
        "archivo": analysis.get("archivo"),
        "identificacion": {
            "archivo": analysis.get("archivo"),
            "case_id": case_id,
            "modo_analisis": analysis.get("modo_analisis"),
            "duration_s": analysis.get("duration_s"),
        },
        "resultado_tiktok": _tiktok_meta(case_id),
        "lecturas": readings,
        "timeline": {
            "findings": analysis.get("findings_motion") or [],
            "loop_observation": analysis.get("loop_observation"),
            "hallazgos_multimodales": features.get("hallazgos") or [],
        },
        "fotogramas": frames[:48],
        "segmentos_marcados": analysis.get("findings_motion") or [],
        "explicacion": _explanation(readings, features),
        "recomendaciones_edicion": recommendations,
        "features": features,
        "prohibiciones": readings.get("prohibiciones"),
    }


def _explanation(readings: dict, features: dict) -> str:
    a = readings["A_cumplimiento_visual"].get("valor")
    b = readings["B_riesgo_tecnico"].get("valor")
    c = readings["C_confianza_analisis"].get("valor")
    d = readings["D_similitud_penalizados"].get("valor")
    parts = [
        f"Cumplimiento visual (A)={a}; riesgo técnico 2.0.0 (B)={b}; "
        f"confianza del análisis (C)={c}; similitud con penalizados (D)={d}."
    ]
    if features.get("slideshow"):
        parts.append("Se observa patrón tipo slideshow/presentación.")
    if features.get("congelamientos_prolongados"):
        parts.append(f"Hay congelamientos; tramo quieto máx. {features.get('tramo_quieto_max_s')} s.")
    if features.get("movimiento_real"):
        parts.append("Hay indicios de movimiento real en la secuencia.")
    parts.append("Esto no es una probabilidad de aprobación de TikTok.")
    return " ".join(parts)


def _edit_recommendations(features: dict, analysis: dict) -> list[str]:
    tips = []
    if features.get("slideshow") or features.get("usa_fotografias"):
        tips.append("Sustituye diapositivas o fotos fijas por planos con persona y producto en movimiento continuo.")
    if features.get("congelamientos_prolongados") or float(features.get("tramo_quieto_max_s") or 0) >= 1.2:
        tips.append("Acorta o elimina tramos quietos >1.2 s; introduce gesto o manipulación del producto.")
    if features.get("loops"):
        tips.append("Evita bucles de la misma imagen; graba un plano único sin repetir el fotograma.")
    if features.get("fotos_pantalla_completa"):
        tips.append("No uses fotografías a pantalla completa del producto; muestra el objeto físico en mano.")
    if features.get("solo_movimiento_camara") and not features.get("producto_se_mueve"):
        tips.append("El paneo solo no basta: mueve el producto o la persona dentro del cuadro.")
    if not tips:
        tips.append("Mantén interacción persona–producto y evita pantallas estáticas al final.")
    tips.append("Estas recomendaciones son experimentales (2.1.1-exp) y no garantizan el resultado en TikTok Shop.")
    return tips


def list_experimental_cases(data_dir: Path | None = None) -> list[dict]:
    from app.marco21_ia import ia_root

    rows = []
    seen = set()
    ia_analyses = ia_root(data_dir) / "analyses"
    for provider in ("openai", "claude"):
        folder = ia_analyses / provider
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("modo_analisis") == "opencv_proxy":
                continue
            case_id = payload.get("case_id") or path.stem
            key = (case_id, payload.get("modo_analisis"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "case_id": case_id,
                    "archivo": payload.get("archivo"),
                    "asserted_group_meta": payload.get("asserted_group_meta"),
                    "modo_analisis": payload.get("modo_analisis"),
                    "usage": bool(payload.get("usage")),
                }
            )
    return rows
