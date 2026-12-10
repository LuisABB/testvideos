"""Adaptador de visión. Por defecto no sale nada del equipo.

El comentario local sale de las métricas ya medidas. No es un modelo multimodal
y no observa movimiento continuo. Si se activa OpenAI, se envían fotogramas
sueltos con su marca de tiempo y un resumen de esas métricas.
"""

from __future__ import annotations

import base64
from pathlib import Path

import cv2
import numpy as np

from app.config import get_settings


def vision_status(allow_external: bool) -> dict:
    settings = get_settings()
    if settings.ai_provider in {"", "none"}:
        return {
            "available": False,
            "provider": "none",
            "detail": "No hay proveedor multimodal. El análisis de secuencia usa solo las métricas locales.",
        }
    if settings.ai_provider != "openai":
        return {
            "available": False,
            "provider": settings.ai_provider,
            "detail": "El único adaptador implementado es openai. Déjalo en none para trabajar en local.",
        }
    if not settings.openai_api_key:
        return {"available": False, "provider": "openai", "detail": "Falta OPENAI_API_KEY en el servidor."}
    if not allow_external:
        return {
            "available": False,
            "provider": "openai",
            "detail": "El envío de fotogramas está apagado en Ajustes. No se ha subido nada.",
        }
    return {
        "available": True,
        "provider": "openai",
        "detail": (
            f"Se enviarían hasta 8 JPEG al modelo {settings.openai_vision_model}. "
            "OpenAI cobra por tokens de imagen; consulta el precio vigente. No se envía el archivo de video completo."
        ),
    }


def local_observations(motion: dict) -> list[str]:
    notes = [
        "Estas observaciones salen de las métricas de fotogramas, en orden de tiempo. No las escribió un modelo de video."
    ]
    notes.append(
        f"De {motion['duration_s']:.2f} s, {motion['real_motion_s']:.2f} s tienen movimiento interno "
        f"y {motion['cut_s']:.2f} s corresponden a cortes. Un corte no es movimiento del reloj."
    )
    if motion["slideshow"]:
        notes.append(
            "La secuencia parece una presentación: varios tramos quietos separados por cambios de plano."
        )
    for finding in motion["findings"]:
        if finding["module"] != "visual":
            continue
        notes.append(
            f"A los {finding['start_s']:.2f}–{finding['end_s']:.2f} s: {finding['title'].lower()} "
            f"({finding['metric_name']}={finding['metric_value']})."
        )
    if not any(item["module"] == "visual" and item["severity"] != "info" for item in motion["findings"]):
        notes.append("No hubo un tramo largo con variación por debajo del umbral.")
    return notes


def _jpeg_b64(frame: np.ndarray) -> str:
    ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if not ok:
        return ""
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def analyze_external(frames: list[tuple[float, np.ndarray, str]]) -> dict:
    """frames: (t, bgr, nota de métrica)."""
    status = vision_status(True)
    if not status["available"]:
        return {"status": "unavailable", "detail": status["detail"], "comment": ""}
    settings = get_settings()
    import httpx

    content: list[dict] = [
        {
            "type": "text",
            "text": (
                "Estás viendo fotogramas sueltos de un anuncio de reloj, no el video continuo. "
                "Cada imagen trae su segundo y una métrica ya medida de movimiento. "
                "No afirmes que observaste movimiento continuo. No apruebes el video. "
                "No digas con certeza que es generado por IA. "
                "Comenta en español, en menos de 180 palabras: claridad del reloj, "
                "si la toma parece una foto sostenida, cambios de perspectiva y saltos entre escenas."
            ),
        }
    ]
    used = 0
    for timestamp, frame, note in frames[:8]:
        encoded = _jpeg_b64(frame)
        if not encoded:
            continue
        content.append({"type": "text", "text": f"Fotograma en t={timestamp:.2f}s. Medición local: {note}"})
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
        used += 1
    if used == 0:
        return {"status": "error", "detail": "No se pudieron preparar los fotogramas.", "comment": ""}
    response = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.openai_api_key}"},
        json={
            "model": settings.openai_vision_model,
            "messages": [{"role": "user", "content": content}],
            "max_completion_tokens": 500,
        },
        timeout=120,
    )
    if response.status_code >= 400:
        return {
            "status": "error",
            "detail": f"El modelo respondió HTTP {response.status_code}. No se inventa un comentario.",
            "comment": "",
        }
    message = response.json()["choices"][0]["message"]["content"]
    return {
        "status": "ok",
        "detail": status["detail"] + f" Se enviaron {used} fotogramas.",
        "comment": message.strip(),
        "frames_sent": used,
    }


def indicator_score(motion: dict, aspect_count: int) -> tuple[float, str, list[str]]:
    indicators = []
    if motion.get("slideshow"):
        indicators.append("La estructura es de presentación de imágenes, no de un plano continuo.")
    if any(item["type"] == "zoom" for item in motion["findings"]):
        indicators.append("Hay un zoom que se explica como acercamiento de una misma imagen.")
    if aspect_count:
        indicators.append(
            "El centro del encuadre cambia mientras el entorno sigue quieto. "
            "Puede ser montaje o una inconsistencia generativa; no es una prueba de origen."
        )
    if motion.get("longest_low_variation_s", 0) >= 3:
        indicators.append("Hay una fotografía o un fotograma fijo de 3 s o más.")
    score = min(100.0, 25.0 * len(indicators))
    category = "revisar" if indicators else "sin_alertas_importantes"
    return score, category, indicators
