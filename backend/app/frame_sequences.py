"""Extractor temporal experimental (Marco 2.1). No sustituye el muestreo 2.0.0."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from app.config import default_thresholds
from app.media import grab_frames, save_jpeg
from app.motion import analyze_video


def plan_timestamps(path: Path, base_fps: float = 2.0, settings: dict | None = None) -> dict:
    """Planifica timestamps: 2 FPS + cortes + entorno de tramos quietos."""
    settings = settings or default_thresholds()
    motion, _samples = analyze_video(str(path), settings)
    duration = float(motion["duration_s"])
    stamps: set[float] = {0.0, max(0.0, duration - 0.05)}
    step = 1.0 / max(base_fps, 0.1)
    cursor = 0.0
    while cursor < duration:
        stamps.add(round(cursor, 3))
        cursor += step
    for segment in motion.get("segments") or []:
        if segment.get("label") in {"cut", "frozen", "static", "black"}:
            start = float(segment["start_s"])
            end = float(segment["end_s"])
            stamps.update({round(start, 3), round((start + end) / 2, 3), round(end, 3)})
            stamps.add(round(max(0.0, start - 0.2), 3))
            stamps.add(round(min(duration, end + 0.2), 3))
    for finding in motion.get("findings") or []:
        start = float(finding["start_s"])
        end = float(finding["end_s"])
        stamps.update({round(start, 3), round((start + end) / 2, 3), round(max(start, end - 0.05), 3)})
    observation = motion.get("loop_observation")
    if observation:
        stamps.update(
            {
                round(float(observation["start_s"]), 3),
                round(float(observation["end_s"]), 3),
                round((float(observation["start_s"]) + float(observation["end_s"])) / 2, 3),
            }
        )
    ordered = sorted(stamps)
    return {
        "duration_s": duration,
        "base_fps": base_fps,
        "timestamps": ordered,
        "motion_summary": {
            "real_motion_s": motion.get("real_motion_s"),
            "low_variation_s": motion.get("low_variation_s"),
            "longest_low_variation_s": motion.get("longest_low_variation_s"),
            "cut_count": motion.get("cut_count"),
            "slideshow": motion.get("slideshow"),
            "loop": motion.get("loop"),
            "risk_score": motion.get("risk_score"),
            "technical_severity_peak": motion.get("technical_severity_peak"),
            "category": motion.get("category"),
        },
        "segments": motion.get("segments") or [],
        "findings": [
            {
                "type": item.get("type"),
                "start_s": item.get("start_s"),
                "end_s": item.get("end_s"),
                "title": item.get("title"),
            }
            for item in motion.get("findings") or []
            if item.get("module") == "visual"
        ],
        "loop_observation": motion.get("loop_observation"),
    }


def extract_sequences(path: Path, output_dir: Path, base_fps: float = 2.0, settings: dict | None = None) -> dict:
    plan = plan_timestamps(path, base_fps=base_fps, settings=settings)
    output_dir.mkdir(parents=True, exist_ok=True)
    frames = grab_frames(path, plan["timestamps"])
    saved = []
    for index, stamp in enumerate(plan["timestamps"]):
        image = frames.get(stamp)
        if image is None:
            nearest = min(frames, key=lambda item: abs(item - stamp), default=None) if frames else None
            if nearest is None:
                continue
            image = frames[nearest]
            stamp = nearest
        name = f"frame_{index:04d}_{stamp:.3f}.jpg"
        target = output_dir / name
        save_jpeg(image, target, max_width=640)
        saved.append({"t": round(float(stamp), 3), "path": str(target), "index": index})
    sequences = _group_sequences(saved, plan)
    payload = {
        **plan,
        "archivo": path.name,
        "frames": saved,
        "secuencias": sequences,
        "n_frames": len(saved),
    }
    (output_dir / "index.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _group_sequences(frames: list[dict], plan: dict) -> list[dict]:
    """Agrupa fotogramas en ventanas cortas con timestamps para el proveedor multimodal."""
    if not frames:
        return []
    windows = []
    size = 6
    for start in range(0, len(frames), size):
        chunk = frames[start : start + size]
        windows.append(
            {
                "timestamp_inicio": chunk[0]["t"],
                "timestamp_fin": chunk[-1]["t"],
                "frames": chunk,
                "motivo": "muestreo_2fps",
            }
        )
    for finding in plan.get("findings") or []:
        start = float(finding["start_s"])
        end = float(finding["end_s"])
        nearby = [frame for frame in frames if start - 0.4 <= frame["t"] <= end + 0.4]
        if nearby:
            windows.append(
                {
                    "timestamp_inicio": nearby[0]["t"],
                    "timestamp_fin": nearby[-1]["t"],
                    "frames": nearby[:8],
                    "motivo": f"hallazgo_{finding.get('type')}",
                }
            )
    return windows


def opencv_feature_proxy(plan: dict) -> dict:
    """Rellena el schema multimodal con señales OpenCV cuando no hay API externa."""
    motion = plan.get("motion_summary") or {}
    duration = float(plan.get("duration_s") or 0) or 1.0
    real = float(motion.get("real_motion_s") or 0)
    quiet = float(motion.get("longest_low_variation_s") or 0)
    low = float(motion.get("low_variation_s") or 0)
    slideshow = bool(motion.get("slideshow"))
    loop = bool(motion.get("loop"))
    return {
        "proveedor": "opencv_proxy",
        "persona_real": None,
        "producto_fisico": None,
        "persona_se_mueve": None,
        "producto_se_mueve": real > duration * 0.4,
        "movimiento_real": real > duration * 0.4,
        "movimiento_artificial": slideshow or loop,
        "solo_movimiento_camara": None,
        "fondo_estatico": low / duration >= 0.15 or quiet >= 1.2,
        "usa_fotografias": slideshow or quiet >= 1.2,
        "slideshow": slideshow,
        "imagenes_repetidas": loop,
        "loops": loop,
        "congelamientos_prolongados": quiet >= 1.2,
        "fotos_pantalla_completa": slideshow,
        "zoom_artificial": False,
        "transiciones_simulan_movimiento": (motion.get("cut_count") or 0) >= 4 and real < duration * 0.5,
        "interaccion_persona_producto": None,
        "duracion_dinamica_s": round(real, 3),
        "proporcion_dinamica": round(real / duration, 4),
        "tramo_quieto_max_s": round(quiet, 3),
        "riesgo_tecnico": motion.get("risk_score"),
        "gravedad_tecnica": motion.get("technical_severity_peak"),
        "hallazgos": [
            {
                "timestamp_inicio": item.get("start_s"),
                "timestamp_fin": item.get("end_s"),
                "duracion_s": round(float(item.get("end_s") or 0) - float(item.get("start_s") or 0), 3),
                "descripcion_visual": item.get("title"),
                "caracteristica": item.get("type"),
                "nivel_confianza": 0.6,
                "evidencia": "medición OpenCV local; no es un dictamen de TikTok",
                "relacion_still_frame": "hipótesis experimental a partir de baja variación o bucle",
            }
            for item in plan.get("findings") or []
        ],
        "nota": (
            "Proxy local OpenCV para reproducibilidad sin API. "
            "No sustituye el análisis multimodal y no afirma una infracción."
        ),
    }
