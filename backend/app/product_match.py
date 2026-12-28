"""Compara el producto del video con las fotos de la ficha.

Sin OPENAI_API_KEY no se inventa una coincidencia: se dejan las fotos al lado
de los cuadros más nítidos para revisarlas a ojo. Con clave, un modelo de
visión revisa esfera, subesferas, fecha, índices, logotipo, colores y variante.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import cv2
import numpy as np

from app.config import get_settings
from app.media import save_jpeg

MATCH_RISK_ALTO = 62.0
MATCH_RISK_REVISAR = 35.0
MAX_REFERENCE_SEND = 6
MAX_FRAME_SEND = 4


def product_vision_status() -> dict:
    settings = get_settings()
    if not settings.openai_api_key:
        return {
            "available": False,
            "provider": "none",
            "detail": (
                "Falta OPENAI_API_KEY en el servidor. Se muestran las fotos de referencia "
                "junto a los cuadros más nítidos del video para revisarlas a ojo. "
                "No se inventa una coincidencia ni un desajuste."
            ),
        }
    return {
        "available": True,
        "provider": "openai",
        "detail": (
            f"La comparación del producto usa el modelo {settings.openai_vision_model}. "
            "Se envían fotos de la ficha y cuadros nítidos del video, no el archivo completo."
        ),
    }


def load_bgr(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        payload = path.read_bytes()
        array = np.frombuffer(payload, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"No se pudo abrir la imagen {path.name}.")
    return image


def sharpness(frame: np.ndarray) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _hsv_hist(image: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def closest_reference(frame: np.ndarray, references: list[tuple[str, np.ndarray, str]]) -> tuple[str, np.ndarray, str] | None:
    """Elige la foto de la ficha más parecida en color. No demuestra identidad."""
    if not references:
        return None
    frame_hist = _hsv_hist(frame)
    best = references[0]
    best_score = -1.0
    for item in references:
        score = float(cv2.compareHist(frame_hist, _hsv_hist(item[1]), cv2.HISTCMP_CORREL))
        if score > best_score:
            best_score = score
            best = item
    return best


def pick_sharp_frames(frames: dict[float, np.ndarray], limit: int = MAX_FRAME_SEND) -> list[tuple[float, np.ndarray, float]]:
    scored = []
    for stamp, frame in frames.items():
        if frame is None or frame.size == 0:
            continue
        scored.append((float(stamp), frame, sharpness(frame)))
    scored.sort(key=lambda item: item[2], reverse=True)
    chosen: list[tuple[float, np.ndarray, float]] = []
    for stamp, frame, score in scored:
        if any(abs(stamp - other[0]) < 0.45 for other in chosen):
            continue
        chosen.append((stamp, frame, score))
        if len(chosen) >= limit:
            break
    chosen.sort(key=lambda item: item[0])
    return chosen


def _jpeg_b64(frame: np.ndarray) -> str:
    ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not ok:
        return ""
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def _spread(items: list, limit: int) -> list:
    if len(items) <= limit:
        return items
    if limit <= 1:
        return items[:1]
    last = len(items) - 1
    indexes = sorted({round(i * last / (limit - 1)) for i in range(limit)})
    return [items[index] for index in indexes]


VISION_PROMPT = """Comparas fotos de la ficha de un producto con cuadros nítidos de un video de venta.
Responde SOLO un JSON válido, sin markdown, con esta forma:
{
  "match": true o false,
  "severity": "none" | "revisar" | "alto",
  "mismatches": [
    {
      "timestamp_s": número,
      "variant": "nombre corto de la variante vista en el video",
      "differences": ["diseño de la esfera", "subesferas", "ventana de fecha", "índices", "logotipo", "color", "variante no listada"],
      "reason_es": "frase en español que nombre la variante, el segundo y qué difiere"
    }
  ],
  "notes": "observación breve en español"
}

Reglas:
- Compara el producto físico, no el fondo ni a la persona.
- Si es un reloj, revisa con detalle el diseño de la esfera: subesferas presentes o inventadas, ventana de fecha, índices o números, agujas, logotipo y su ortografía, color de esfera, caja, bisel y correa.
- Un dial minimalista de tres agujas no coincide con una esfera que en la ficha tiene subesferas, fecha u otro trazado.
- Una variante de color que no aparece en las fotos de la ficha es un desajuste.
- El ángulo, el reflejo o un recorte no bastan para declarar un desajuste.
- Si no puedes ver el producto con claridad, match=true, severity=none y explícalo en notes. No inventes un defecto.
- Si hay un desajuste real de diseño, match=false y severity=alto.
- reason_es debe parecerse a un aviso de ficha: el producto que aparece en el video difiere del que se vende en cuanto a [detalle concreto].
- timestamp_s es el segundo del cuadro del video donde se ve el desajuste.
"""


def _parse_vision_json(text: str) -> dict:
    blob = (text or "").strip()
    if blob.startswith("```"):
        blob = re.sub(r"^```(?:json)?", "", blob).strip()
        blob = re.sub(r"```$", "", blob).strip()
    try:
        payload = json.loads(blob)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", blob, re.S)
        if not match:
            raise
        payload = json.loads(match.group(0))
    if not isinstance(payload, dict):
        raise ValueError("La respuesta de visión no es un objeto.")
    return payload


def call_product_vision(references: list[tuple[str, np.ndarray]], frames: list[tuple[float, np.ndarray]]) -> dict:
    status = product_vision_status()
    if not status["available"]:
        return {"status": "unavailable", "detail": status["detail"], "payload": None}
    settings = get_settings()
    import httpx

    content: list[dict] = [{"type": "text", "text": VISION_PROMPT}]
    sent_refs = 0
    for ref_id, image in _spread(references, MAX_REFERENCE_SEND):
        encoded = _jpeg_b64(image)
        if not encoded:
            continue
        content.append({"type": "text", "text": f"Foto de referencia de la ficha ({ref_id})."})
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
        sent_refs += 1
    sent_frames = 0
    for stamp, frame in frames[:MAX_FRAME_SEND]:
        encoded = _jpeg_b64(frame)
        if not encoded:
            continue
        content.append({"type": "text", "text": f"Cuadro del video en t={stamp:.2f}s."})
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
        sent_frames += 1
    if sent_refs == 0 or sent_frames == 0:
        return {"status": "error", "detail": "No se pudieron preparar las fotos para comparar.", "payload": None}
    try:
        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            json={
                "model": settings.openai_vision_model,
                "messages": [{"role": "user", "content": content}],
                "max_completion_tokens": 700,
                "response_format": {"type": "json_object"},
            },
            timeout=120,
        )
    except httpx.HTTPError:
        return {
            "status": "error",
            "detail": "No se pudo contactar al modelo de visión. La comparación automática no se inventa.",
            "payload": None,
        }
    if response.status_code >= 400:
        return {
            "status": "error",
            "detail": f"El modelo respondió HTTP {response.status_code}. No se inventa un desajuste.",
            "payload": None,
        }
    try:
        message = response.json()["choices"][0]["message"]["content"]
        payload = _parse_vision_json(message)
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return {
            "status": "error",
            "detail": "El modelo no devolvió una comparación usable. No se inventa un desajuste.",
            "payload": None,
        }
    return {
        "status": "ok",
        "detail": status["detail"] + f" Se enviaron {sent_refs} fotos de la ficha y {sent_frames} cuadros.",
        "payload": payload,
        "frames_sent": sent_frames,
        "references_sent": sent_refs,
    }


def _finding_reason(item: dict) -> str:
    reason = str(item.get("reason_es") or "").strip()
    if reason:
        return reason
    variant = str(item.get("variant") or "El producto").strip()
    differences = [str(part).strip() for part in (item.get("differences") or []) if str(part).strip()]
    detail = ", ".join(differences) if differences else "el diseño"
    stamp = item.get("timestamp_s")
    when = f" a los {float(stamp):.1f} s" if stamp is not None else ""
    return (
        f"{variant} que aparece en el video{when} difiere del producto correspondiente "
        f"que se vende en cuanto a {detail}."
    )


def findings_from_payload(payload: dict, duration_s: float) -> list[dict]:
    if payload.get("match") is True and str(payload.get("severity") or "none") == "none":
        return []
    mismatches = list(payload.get("mismatches") or [])
    if payload.get("match") is False and not mismatches:
        mismatches = [
            {
                "timestamp_s": 0,
                "variant": "El producto",
                "differences": ["diseño"],
                "reason_es": (
                    "El producto que aparece en el video difiere del producto correspondiente "
                    "que se vende en cuanto al diseño."
                ),
            }
        ]
    severity = str(payload.get("severity") or "alto")
    if severity not in {"alto", "revisar"}:
        severity = "alto" if payload.get("match") is False else "revisar"
    findings = []
    for index, item in enumerate(mismatches, start=1):
        stamp = float(item.get("timestamp_s") or 0)
        stamp = min(max(0.0, stamp), max(0.0, duration_s))
        differences = [str(part).strip() for part in (item.get("differences") or []) if str(part).strip()]
        detail = ", ".join(differences) if differences else "diseño"
        findings.append(
            {
                "id": f"product-mismatch-{index}",
                "module": "product",
                "type": "product_mismatch",
                "severity": severity,
                "cuenta_en_riesgo": True,
                "start_s": round(stamp, 3),
                "end_s": round(stamp, 3),
                "title": "El producto del video no coincide con la ficha",
                "reason": _finding_reason(item),
                "recommendation": (
                    f"Corta o rehaz el tramo de {stamp:.1f} s. El producto tiene que verse igual que en las fotos de la ficha: "
                    f"mismo {detail}. Si es un reloj, copia la esfera real: subesferas, ventana de fecha, índices, logotipo y colores. "
                    "No uses una variante que no esté en esa ficha."
                ),
                "confidence": 0.74,
                "confidence_basis": (
                    "0.74 fijo: el modelo de visión marcó un desajuste entre la ficha y un cuadro nítido. "
                    "No es la probabilidad de una sanción."
                ),
                "metric_name": "desajustes_de_producto",
                "metric_value": len(mismatches),
                "metric_formula": (
                    "Si hay un desajuste de diseño, el módulo de producto fija un piso de riesgo. "
                    "No es una lectura del sistema de TikTok."
                ),
                "metrics": {"timestamp_s": round(stamp, 3)},
                "technical_severity": MATCH_RISK_ALTO if severity == "alto" else MATCH_RISK_REVISAR,
                "technical_severity_basis": (
                    "Piso del módulo de producto cuando la ficha y el video no muestran el mismo diseño."
                ),
                "evidence": [],
            }
        )
    return findings


def risk_from_findings(findings: list[dict]) -> tuple[float | None, str | None]:
    if not findings:
        return 0.0, "sin_alertas_importantes"
    if any(item["severity"] == "alto" for item in findings):
        return MATCH_RISK_ALTO, "riesgo_alto"
    return MATCH_RISK_REVISAR, "revisar"


def compare_product(
    references: list[tuple[str, Path, str]],
    frames: dict[float, np.ndarray],
    evidence_dir: Path,
    analysis_id: str,
    duration_s: float,
    product_url: str,
    vision_fn=None,
) -> dict:
    loaded_refs: list[tuple[str, np.ndarray, str]] = []
    saved_refs = []
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for ref_id, path, source_url in references:
        try:
            image = load_bgr(path)
        except ValueError:
            continue
        name = f"ref_{ref_id}.jpg"
        save_jpeg(image, evidence_dir / name, max_width=720)
        url = f"/api/analyses/{analysis_id}/evidence/{name}"
        loaded_refs.append((ref_id, image, url))
        saved_refs.append({"id": ref_id, "url": url, "source_url": source_url, "label": "Foto de referencia"})
    sharp = pick_sharp_frames(frames)
    saved_frames = []
    for stamp, frame, score in sharp:
        name = f"product_frame_{int(round(stamp * 1000)):06d}.jpg"
        save_jpeg(frame, evidence_dir / name, max_width=720)
        saved_frames.append(
            {
                "t": round(stamp, 3),
                "url": f"/api/analyses/{analysis_id}/evidence/{name}",
                "sharpness": round(score, 2),
                "label": "Cuadro del video",
            }
        )
    pairs = []
    frame_lookup = {round(stamp, 3): frame for stamp, frame, _score in sharp}
    for frame_info in saved_frames:
        frame = frame_lookup.get(frame_info["t"])
        chosen = closest_reference(frame, loaded_refs) if frame is not None else None
        if chosen is None:
            break
        ref_id, _image, ref_url = chosen
        pairs.append(
            {
                "reference_id": ref_id,
                "reference_url": ref_url,
                "reference_label": "Foto de referencia",
                "frame_url": frame_info["url"],
                "frame_label": "Cuadro del video",
                "t": frame_info["t"],
            }
        )
    comparison = {
        "product_url": product_url,
        "references": saved_refs,
        "frames": saved_frames,
        "pairs": pairs,
        "caption": "Foto de referencia vs. Cuadro del video",
    }
    if not loaded_refs:
        return {
            "status": "error",
            "detail": "No se pudieron leer las fotos de referencia.",
            "risk_score": None,
            "category": None,
            "findings": [],
            "notes": ["No se pudieron leer las fotos de referencia."],
            "comparison": comparison,
            "formula": "Sin fotos legibles no hay puntuación de coincidencia.",
        }
    vision = (vision_fn or call_product_vision)(
        [(ref_id, image) for ref_id, image, _url in loaded_refs],
        [(stamp, frame) for stamp, frame, _score in sharp],
    )
    comparison["vision"] = {"status": vision["status"], "detail": vision["detail"]}
    if vision["status"] != "ok" or not vision.get("payload"):
        return {
            "status": vision["status"],
            "detail": vision["detail"],
            "risk_score": None,
            "category": None,
            "findings": [],
            "notes": [vision["detail"]],
            "comparison": comparison,
            "formula": "Sin comparación automática no hay puntuación de coincidencia. El riesgo visual no cambia.",
        }
    payload = vision["payload"]
    findings = findings_from_payload(payload, duration_s)
    # Attach nearest evidence to each finding.
    for finding in findings:
        nearest_frame = min(saved_frames, key=lambda item: abs(item["t"] - finding["start_s"]), default=None)
        evidence = []
        pair = next((item for item in pairs if nearest_frame and item["frame_url"] == nearest_frame["url"]), None)
        if pair:
            evidence.append({"t": None, "url": pair["reference_url"]})
            pair["mismatch"] = True
        elif saved_refs:
            evidence.append({"t": None, "url": saved_refs[0]["url"]})
        if nearest_frame:
            evidence.append({"t": nearest_frame["t"], "url": nearest_frame["url"]})
        finding["evidence"] = evidence
    pairs.sort(key=lambda item: (not item.get("mismatch"), item.get("t") or 0))
    # Deduplicate pairs by frame url, mismatch first.
    unique_pairs = []
    seen = set()
    for pair in pairs:
        key = pair.get("frame_url")
        if not key or key in seen:
            continue
        seen.add(key)
        unique_pairs.append(pair)
    comparison["pairs"] = unique_pairs
    score, category = risk_from_findings(findings)
    notes = [vision["detail"]]
    if payload.get("notes"):
        notes.append(str(payload["notes"]))
    if not findings:
        notes.append("La visión no marcó un desajuste de diseño entre la ficha y los cuadros nítidos.")
    return {
        "status": "ok",
        "detail": vision["detail"],
        "risk_score": score,
        "category": category,
        "findings": findings,
        "notes": notes,
        "comparison": comparison,
        "formula": (
            f"Si hay un desajuste alto de diseño, el riesgo de producto es {MATCH_RISK_ALTO:.0f} "
            f"y pone piso al riesgo global. Si el desajuste es menor, el piso es {MATCH_RISK_REVISAR:.0f}. "
            "Sin desajuste el módulo vale 0. No es una probabilidad de sanción."
        ),
        "payload": payload,
    }
