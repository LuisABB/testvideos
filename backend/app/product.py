"""Comparación visual con fotos del reloj. No afirma identidad ni autenticidad."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def _hsv_hist(image: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _prepare(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest <= 480:
        return image
    scale = 480 / longest
    return cv2.resize(image, (int(width * scale), int(height * scale)), interpolation=cv2.INTER_AREA)


def histogram_similarity(left: np.ndarray, right: np.ndarray) -> float:
    return float(cv2.compareHist(_hsv_hist(_prepare(left)), _hsv_hist(_prepare(right)), cv2.HISTCMP_CORREL))


def compare_references(references: list[tuple[str, np.ndarray]], frames: list[tuple[float, np.ndarray]]) -> dict:
    """references: (id, bgr). frames: (t, bgr)."""
    if not references:
        return {
            "status": "skipped",
            "detail": "No hay fotos del reloj. La fidelidad respecto a tu producto no se comprobó.",
            "best_similarity": None,
            "pairs": [],
        }
    if not frames:
        return {
            "status": "error",
            "detail": "No hubo fotogramas para comparar.",
            "best_similarity": None,
            "pairs": [],
        }
    best = -1.0
    best_pair = None
    pairs = []
    for ref_id, ref in references:
        ref_hist_ready = ref
        for timestamp, frame in frames:
            score = histogram_similarity(ref_hist_ready, frame)
            pairs.append({"reference_id": ref_id, "t": round(timestamp, 3), "similarity": round(score, 4)})
            if score > best:
                best = score
                best_pair = {"reference_id": ref_id, "t": round(timestamp, 3), "similarity": round(score, 4)}
    return {
        "status": "ok",
        "detail": (
            "Similitud = correlación de histogramas HSV (tono y saturación), entre −1 y 1. "
            "Un valor alto no demuestra que el reloj del video sea el de la foto."
        ),
        "best_similarity": round(best, 4),
        "best_pair": best_pair,
        "pairs": sorted(pairs, key=lambda item: item["similarity"], reverse=True)[:8],
        "formula": (
            "Si la mejor correlación es ≥ 0.85, esta señal vale 0. "
            "Si está entre 0.55 y 0.85, vale 35. Si es menor que 0.55, vale 55. "
            "No pasa a riesgo alto solo por el histograma: el encuadre y la luz también lo mueven."
        ),
    }


def similarity_score(best: float | None) -> tuple[float, str]:
    if best is None:
        return 0.0, "sin_alertas_importantes"
    if best >= 0.85:
        return 0.0, "sin_alertas_importantes"
    if best >= 0.55:
        return 35.0, "revisar"
    return 55.0, "revisar"


def load_image(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"No se pudo abrir la imagen {path.name}.")
    return image
