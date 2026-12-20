"""QR, contacto fuera de TikTok Shop y marcas de agua de otras plataformas.

La Content Policy de México (secciones 3.11, 3.12 y 3.13.1) pide quitar enlaces,
teléfonos, redes y códigos QR que sacan al usuario de TikTok Shop, y trata una
marca de agua visible como señal de contenido no original. Nada de esto se
marca como infracción confirmada: es una revisión.
"""

from __future__ import annotations

import re

import cv2
import numpy as np

from app.ocr import read_frame

_PHONE = re.compile(
    r"(\+\s?52[\s\-]?\d{2,3}[\s\-]?\d{3,4}[\s\-]?\d{4}|\bwhatsapp\b|\bwa\.me\b|\bwasap\b)",
    re.IGNORECASE,
)
_HANDLE = re.compile(r"(?<![\w.])@[A-Za-z0-9_.]{3,}")
_LINK = re.compile(r"link\s+en\s+(la\s+)?bio", re.IGNORECASE)
_DOMAIN = re.compile(
    r"((?:https?://|www\.)\S+|\b[\w\-]+\.(?:com\.mx|com|mx|net|shop)\b)",
    re.IGNORECASE,
)
_PLATFORM = re.compile(r"\b(tiktok|capcut|douyin|instagram|抖音)\b", re.IGNORECASE)

# Gravedad técnica de una señal que la política de México nombra de forma directa.
# No usa la duración: un QR o un teléfono no dependen de cuántos segundos duren.
QR_SEVERITY = 70.0
CONTACT_SEVERITY = 60.0
WATERMARK_SEVERITY = 55.0


def _corners(frame: np.ndarray) -> list[np.ndarray]:
    height, width = frame.shape[:2]
    box_h = max(24, int(height * 0.18))
    box_w = max(24, int(width * 0.42))
    return [
        frame[0:box_h, 0:box_w],
        frame[0:box_h, width - box_w : width],
        frame[height - box_h : height, 0:box_w],
        frame[height - box_h : height, width - box_w : width],
    ]


def find_contact(fragments: list[dict]) -> list[dict]:
    """fragments: [{t, text, source}]."""
    hits = []
    seen = set()
    for fragment in fragments:
        text = fragment.get("text") or ""
        if not text.strip():
            continue
        kinds = []
        if _PHONE.search(text):
            kinds.append("telefono")
        if _HANDLE.search(text):
            kinds.append("usuario")
        if _LINK.search(text):
            kinds.append("link_en_bio")
        if _DOMAIN.search(text):
            kinds.append("dominio")
        if not kinds:
            continue
        key = (fragment.get("t"), text.casefold(), tuple(kinds))
        if key in seen:
            continue
        seen.add(key)
        hits.append(
            {
                "t": fragment.get("t"),
                "text": text.strip()[:180],
                "kinds": kinds,
                "source": fragment.get("source") or "ocr",
            }
        )
    return hits


def contact_findings(hits: list[dict]) -> list[dict]:
    findings = []
    for index, hit in enumerate(hits, start=1):
        kinds = ", ".join(hit["kinds"])
        findings.append(
            {
                "id": f"contact-{index}",
                "module": "commercial",
                "type": "offplatform_contact",
                "severity": "revisar",
                "cuenta_en_riesgo": True,
                "start_s": hit.get("t") or 0,
                "end_s": hit.get("t") or 0,
                "title": "Dato de contacto fuera de TikTok Shop",
                "reason": (
                    f"Se leyó «{hit['text']}» ({kinds}). "
                    "La Content Policy de México pide quitar teléfonos, redes, sitios y llamados "
                    "que saquen al usuario de TikTok Shop. Hay que verificar que el texto sea eso y no un error del OCR. "
                    "No se marca como infracción confirmada."
                ),
                "recommendation": "Quita el teléfono, el usuario, el dominio o el «link en bio» antes de publicar.",
                "confidence": 0.6,
                "confidence_basis": "Coincidencia de texto. El OCR se equivoca; no es una probabilidad de sanción.",
                "metric_name": "contact_kinds",
                "metric_value": float(len(hit["kinds"])),
                "metric_formula": "Patrones: +52 / WhatsApp / wa.me, @usuario, link en bio, http/www o dominio .com/.mx/.shop.",
                "metrics": {},
                "technical_severity": CONTACT_SEVERITY,
                "technical_severity_basis": (
                    f"{CONTACT_SEVERITY:.0f} puntos fijos por un dato de contacto fuera de la plataforma. "
                    "No depende de la duración. No es una probabilidad de sanción."
                ),
                "evidence": [],
            }
        )
    return findings


def scan_qr(frames: dict[float, np.ndarray], limit: int = 8) -> list[dict]:
    if not frames:
        return []
    detector = cv2.QRCodeDetector()
    stamps = sorted(frames)
    if len(stamps) > limit:
        step = max(1, len(stamps) // limit)
        stamps = stamps[::step][:limit]
    hits = []
    for stamp in stamps:
        frame = frames[stamp]
        try:
            value, points, _ = detector.detectAndDecode(frame)
        except cv2.error:
            continue
        # Hace falta el texto. En esferas de reloj el detector marca un cuadrado
        # y no decodifica nada; eso no es un QR.
        if points is None or not str(value or "").strip():
            continue
        hits.append({"t": stamp, "value": str(value).strip()[:180]})
        break
    return hits


def qr_findings(hits: list[dict]) -> list[dict]:
    findings = []
    for index, hit in enumerate(hits, start=1):
        decoded = f" Contenido leído: «{hit['value']}»." if hit.get("value") else " No se pudo leer el contenido."
        findings.append(
            {
                "id": f"qr-{index}",
                "module": "visual",
                "type": "qr_code",
                "severity": "alto",
                "cuenta_en_riesgo": True,
                "start_s": hit["t"],
                "end_s": hit["t"],
                "title": "Código QR en el video",
                "reason": (
                    "Hay un código QR en el fotograma."
                    + decoded
                    + " La Content Policy de México incluye los códigos QR entre lo que desvía al usuario fuera de TikTok Shop. "
                    "No se marca como infracción confirmada."
                ),
                "recommendation": "Quita el código QR. El enlace de producto tiene que quedarse dentro de TikTok Shop.",
                "confidence": 0.75,
                "confidence_basis": "cv2.QRCodeDetector. 0.75 fijo: puede fallar con un QR muy chico o torcido.",
                "metric_name": "qr",
                "metric_value": 1.0,
                "metric_formula": "1 si QRCodeDetector ve un código en alguna muestra.",
                "metrics": {},
                "technical_severity": QR_SEVERITY,
                "technical_severity_basis": (
                    f"{QR_SEVERITY:.0f} puntos fijos. Un QR no se pondera por duración. No es una probabilidad de sanción."
                ),
                "evidence": [],
            }
        )
    return findings


def scan_watermarks(frames: dict[float, np.ndarray], limit: int = 4) -> list[dict]:
    if not frames:
        return []
    stamps = sorted(frames)
    if len(stamps) > limit:
        step = max(1, len(stamps) // limit)
        stamps = stamps[::step][:limit]
    hits = []
    seen = set()
    for stamp in stamps:
        frame = frames[stamp]
        for corner in _corners(frame):
            if corner.size == 0:
                continue
            enlarged = cv2.resize(corner, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            try:
                fragments = read_frame(enlarged, stamp)
            except Exception:
                fragments = []
            for fragment in fragments:
                text = fragment.get("text") or ""
                match = _PLATFORM.search(text)
                if not match:
                    continue
                name = match.group(1)
                key = name.casefold()
                if key in seen:
                    continue
                seen.add(key)
                hits.append({"t": stamp, "text": text.strip()[:80], "platform": name})
    return hits


def watermark_findings(hits: list[dict]) -> list[dict]:
    findings = []
    for index, hit in enumerate(hits, start=1):
        findings.append(
            {
                "id": f"watermark-{index}",
                "module": "visual",
                "type": "watermark",
                "severity": "revisar",
                "cuenta_en_riesgo": True,
                "start_s": hit["t"],
                "end_s": hit["t"],
                "title": "Posible marca de otra plataforma",
                "reason": (
                    f"En una esquina se leyó «{hit['text']}», parecido a {hit['platform']}. "
                    "La Content Policy de México dice que una marca de agua o un logotipo superpuesto "
                    "es un indicador de contenido no original. Hay que mirar el fotograma: el OCR puede leer mal un brillo. "
                    "No se marca como infracción confirmada."
                ),
                "recommendation": "Quita marcas de TikTok, CapCut, Douyin o Instagram antes de publicar el video en la tienda.",
                "confidence": 0.55,
                "confidence_basis": "Texto de esquina con Tesseract. 0.55 porque una esquina con poco contraste se lee mal.",
                "metric_name": "watermark",
                "metric_value": 1.0,
                "metric_formula": "1 si una esquina contiene TikTok, CapCut, Douyin, Instagram o 抖音.",
                "metrics": {},
                "technical_severity": WATERMARK_SEVERITY,
                "technical_severity_basis": (
                    f"{WATERMARK_SEVERITY:.0f} puntos fijos por una marca de otra plataforma. No es una probabilidad de sanción."
                ),
                "evidence": [],
            }
        )
    return findings


def offplatform_peak(findings: list[dict]) -> float:
    severities = [
        float(item.get("technical_severity") or 0.0)
        for item in findings
        if item.get("type") in {"qr_code", "watermark", "offplatform_contact"} and item.get("cuenta_en_riesgo", True)
    ]
    return max(severities, default=0.0)
