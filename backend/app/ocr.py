"""OCR local con Tesseract, si el binario está en el PATH o en tools/."""

from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import numpy as np

from app.config import PROJECT_ROOT, get_settings


def tesseract_binary() -> str | None:
    system = shutil.which("tesseract")
    if system:
        return system
    wrapper = PROJECT_ROOT / "tools" / "tesseract" / "tesseract.sh"
    if wrapper.is_file():
        return str(wrapper)
    return None


def ocr_status() -> dict:
    binary = tesseract_binary()
    if not binary:
        return {
            "available": False,
            "detail": "Tesseract no está instalado. Ejecuta scripts/install_tesseract_local.sh o instala tesseract-ocr y tesseract-ocr-spa.",
        }
    return {"available": True, "detail": f"Tesseract local ({binary}). El texto no sale del equipo.", "binary": binary}


def read_frame(frame: np.ndarray, timestamp: float) -> list[dict]:
    status = ocr_status()
    if not status["available"]:
        return []
    import pytesseract
    from pytesseract import Output

    pytesseract.pytesseract.tesseract_cmd = status["binary"]
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    raw = pytesseract.image_to_data(rgb, lang=get_settings().tesseract_lang, output_type=Output.DICT)
    lines: dict[tuple, list] = {}
    confs: dict[tuple, list] = {}
    count = len(raw["text"])
    for index in range(count):
        text = (raw["text"][index] or "").strip()
        try:
            confidence = float(raw["conf"][index])
        except (TypeError, ValueError):
            confidence = -1
        if not text or confidence < 45:
            continue
        key = (raw["block_num"][index], raw["par_num"][index], raw["line_num"][index])
        lines.setdefault(key, []).append(text)
        confs.setdefault(key, []).append(confidence)
    fragments = []
    for key, words in lines.items():
        fragments.append(
            {
                "t": round(timestamp, 3),
                "text": " ".join(words),
                "ocr_confidence": round(sum(confs[key]) / len(confs[key]), 1),
                "source": "ocr",
            }
        )
    return fragments


def read_frames(frames: dict[float, np.ndarray], limit: int = 24) -> dict:
    status = ocr_status()
    if not status["available"]:
        return {"status": "unavailable", "detail": status["detail"], "fragments": []}
    stamps = sorted(frames)[:limit]
    fragments: list[dict] = []
    try:
        for stamp in stamps:
            fragments.extend(read_frame(frames[stamp], stamp))
    except Exception as exc:  # noqa: BLE001 — el binario puede fallar si falta un idioma
        return {"status": "error", "detail": f"Tesseract falló: {exc}", "fragments": []}
    deduped = []
    seen = set()
    for fragment in fragments:
        key = (fragment["t"], fragment["text"].casefold())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(fragment)
    return {"status": "ok", "detail": status["detail"], "fragments": deduped}
