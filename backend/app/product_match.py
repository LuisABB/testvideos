"""Compara el producto del video con las fotos de la ficha.

Sin OPENAI_API_KEY no se inventa una coincidencia: se dejan las fotos al lado
de los cuadros del video para revisarlas a ojo. Con clave, un modelo de
visión revisa esfera, índices, anillo interior, logotipo, colores y variante.
"""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import cv2
import numpy as np

from app.config import get_settings
from app.media import save_jpeg

MATCH_RISK_ALTO = 62.0
MATCH_RISK_REVISAR = 35.0
MAX_REFERENCE_SEND = 12
MAX_FRAME_SEND = 8
DEFAULT_PRODUCT_VISION_MODEL = "gpt-4o"


def product_vision_model() -> str:
    """Modelo de la comparación con la ficha. gpt-4o por defecto."""
    dedicated = os.environ.get("MARCO_PRODUCT_VISION_MODEL", "").strip()
    if dedicated:
        return dedicated
    shared = os.environ.get("OPENAI_VISION_MODEL", "").strip()
    if shared:
        return shared
    settings = get_settings()
    configured = (settings.product_vision_model or "").strip()
    return configured or DEFAULT_PRODUCT_VISION_MODEL


def product_vision_status() -> dict:
    settings = get_settings()
    model = product_vision_model()
    if not settings.openai_api_key:
        return {
            "available": False,
            "provider": "none",
            "model": model,
            "detail": (
                "Falta OPENAI_API_KEY en el servidor. Se muestran las fotos de referencia "
                "junto a los cuadros del video para revisarlas a ojo. "
                "No se inventa una coincidencia ni un desajuste."
            ),
        }
    return {
        "available": True,
        "provider": "openai",
        "model": model,
        "detail": (
            f"La comparación del producto usa el modelo {model}. "
            "Se envían fotos frontales de cada variante de la ficha y cuadros repartidos "
            "en el tiempo, con un recorte del producto para leer la esfera."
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


def _gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image


def _downscale(image: np.ndarray, max_side: int = 320) -> tuple[np.ndarray, float]:
    height, width = image.shape[:2]
    side = max(height, width)
    if side <= max_side:
        return image, 1.0
    scale = max_side / float(side)
    resized = cv2.resize(
        image,
        (max(1, int(width * scale)), max(1, int(height * scale))),
        interpolation=cv2.INTER_AREA,
    )
    return resized, scale


def detect_dials(image: np.ndarray) -> list[tuple[int, int, int]]:
    """Círculos grandes que parecen una esfera. Sirve para recortar y puntuar."""
    if image is None or image.size == 0:
        return []
    small, scale = _downscale(image, 320)
    gray = _gray(small)
    height, width = gray.shape[:2]
    side = min(height, width)
    if side < 24:
        return []
    blur = cv2.medianBlur(gray, 5)
    min_radius = max(8, int(side * 0.12))
    max_radius = max(min_radius + 1, int(side * 0.55))
    found = cv2.HoughCircles(
        blur,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=max(12, int(side * 0.22)),
        param1=110,
        param2=32,
        minRadius=min_radius,
        maxRadius=max_radius,
    )
    if found is None:
        return []
    circles = []
    inv = 1.0 / max(scale, 1e-6)
    for raw in found[0]:
        x, y, radius = (float(value) * inv for value in raw)
        if radius <= 0:
            continue
        circles.append((int(round(x)), int(round(y)), int(round(radius))))
    circles.sort(key=lambda item: item[2], reverse=True)
    return circles[:8]


def _white_ratio(image: np.ndarray) -> float:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    white = (hsv[:, :, 1] < 45) & (hsv[:, :, 2] > 195)
    return float(np.mean(white))


def _border_white_ratio(image: np.ndarray) -> float:
    gray = _gray(image)
    band = max(2, min(gray.shape[:2]) // 40)
    border = np.concatenate(
        [gray[:band].ravel(), gray[-band:].ravel(), gray[:, :band].ravel(), gray[:, -band:].ravel()]
    )
    return float(np.mean(border > 220))


def _textiness(image: np.ndarray) -> float:
    gray = _gray(image)
    edges = cv2.Canny(gray, 80, 160)
    return float(np.mean(edges > 0))


def front_shot_score(image: np.ndarray) -> float:
    """Alto en fotos de estudio de frente. Bajo en broches, correas o fichas de texto."""
    if image is None or image.size == 0:
        return 0.0
    small, _scale = _downscale(image, 320)
    white = _white_ratio(small)
    border = _border_white_ratio(small)
    textiness = _textiness(small)
    score = 0.12 + 0.58 * border + 0.30 * white
    if border < 0.28:
        score *= 0.42
    # Ficha de especificaciones: fondo claro, mucho texto y poco producto centrado.
    if white > 0.55 and textiness > 0.085 and border > 0.5:
        score *= 0.5
    if textiness > 0.16 and border < 0.35:
        score *= 0.7
    return max(0.0, min(1.0, score))


def closeup_score(image: np.ndarray) -> float:
    """Prefiere un primer plano de una variante frente a un plano de grupo."""
    if image is None or image.size == 0:
        return 0.0
    height, width = image.shape[:2]
    center = image[height // 5 : 4 * height // 5, width // 5 : 4 * width // 5]
    if center.size == 0:
        center = image
    center_sharp = sharpness(center)
    full_sharp = max(sharpness(image), 1.0)
    ratio = min(1.4, center_sharp / full_sharp)
    circles = detect_dials(image)
    side = float(min(height, width))
    cover = 0.0
    group_penalty = 0.0
    if circles:
        cover = min(1.0, (2.0 * circles[0][2]) / max(side, 1.0))
        if len(circles) >= 3:
            group_penalty = 0.28
    return max(0.0, min(1.0, 0.18 + 0.42 * min(1.0, ratio) + 0.45 * cover - group_penalty))


def product_region_crop(image: np.ndarray) -> np.ndarray:
    """Recorte centrado en la esfera o en el producto, ampliado para leer detalle."""
    height, width = image.shape[:2]
    circles = detect_dials(image)
    if circles:
        if len(circles) >= 3:
            xs = [item[0] for item in circles]
            ys = [item[1] for item in circles]
            rs = [item[2] for item in circles]
            x0 = max(0, min(x - r for x, r in zip(xs, rs)) - 8)
            y0 = max(0, min(y - r for y, r in zip(ys, rs)) - 8)
            x1 = min(width, max(x + r for x, r in zip(xs, rs)) + 8)
            y1 = min(height, max(y + r for y, r in zip(ys, rs)) + 8)
        else:
            x, y, radius = circles[0]
            pad = int(radius * 0.28) + 6
            x0 = max(0, x - radius - pad)
            y0 = max(0, y - radius - pad)
            x1 = min(width, x + radius + pad)
            y1 = min(height, y + radius + pad)
    else:
        margin_x = int(width * 0.18)
        margin_y = int(height * 0.18)
        x0, y0, x1, y1 = margin_x, margin_y, width - margin_x, height - margin_y
    crop = image[y0:y1, x0:x1]
    if crop.size == 0:
        crop = image
    ch, cw = crop.shape[:2]
    short = min(ch, cw)
    if short < 512:
        scale = 512 / max(short, 1)
        crop = cv2.resize(crop, (max(1, int(cw * scale)), max(1, int(ch * scale))), interpolation=cv2.INTER_CUBIC)
    return crop


def _pair_image(item: tuple) -> np.ndarray:
    return item[1]


def closest_reference(frame: np.ndarray, references: list[tuple]) -> tuple | None:
    """Elige la foto frontal de la ficha más parecida. Evita broches y fichas."""
    if not references:
        return None
    frame_crop = product_region_crop(frame)
    frame_hist = _hsv_hist(frame_crop)
    best = references[0]
    best_score = -1e9
    for item in references:
        image = _pair_image(item)
        crop = product_region_crop(image)
        color = float(cv2.compareHist(frame_hist, _hsv_hist(crop), cv2.HISTCMP_CORREL))
        front = front_shot_score(image)
        score = color + 0.55 * front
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


def pick_representative_frames(
    frames: dict[float, np.ndarray],
    limit: int = MAX_FRAME_SEND,
) -> list[tuple[float, np.ndarray, float]]:
    """Reparte cuadros en el tiempo y prefiere primeros planos de cada variante."""
    scored: list[tuple[float, np.ndarray, float, float]] = []
    for stamp, frame in frames.items():
        if frame is None or frame.size == 0:
            continue
        scored.append((float(stamp), frame, sharpness(frame), closeup_score(frame)))
    if not scored:
        return []
    scored.sort(key=lambda item: item[0])
    if len(scored) <= limit:
        return [(stamp, frame, sharp) for stamp, frame, sharp, _close in scored]

    t0 = scored[0][0]
    t1 = scored[-1][0]
    duration = max(t1 - t0, 0.001)
    n_buckets = min(limit, max(3, int(round(duration / 1.7)) or 1), len(scored))
    buckets: list[list[tuple[float, np.ndarray, float, float]]] = [[] for _ in range(n_buckets)]
    max_sharp = max(item[2] for item in scored) or 1.0
    for item in scored:
        index = min(n_buckets - 1, int((item[0] - t0) / duration * n_buckets))
        buckets[index].append(item)

    chosen: list[tuple[float, np.ndarray, float, float]] = []

    def _rank(item: tuple[float, np.ndarray, float, float]) -> float:
        return 0.42 * (item[2] / max_sharp) + 0.58 * item[3]

    for bucket in buckets:
        if not bucket:
            continue
        best = max(bucket, key=_rank)
        if any(abs(best[0] - other[0]) < 0.35 for other in chosen):
            continue
        chosen.append(best)

    leftovers = [item for item in scored if all(abs(item[0] - other[0]) >= 0.35 for other in chosen)]
    leftovers.sort(key=_rank, reverse=True)
    for item in leftovers:
        if len(chosen) >= limit:
            break
        chosen.append(item)

    chosen.sort(key=lambda item: item[0])
    return [(stamp, frame, sharp) for stamp, frame, sharp, _close in chosen[:limit]]


def _jpeg_b64(frame: np.ndarray, quality: int = 86) -> str:
    ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def variant_key(source_url: str) -> str:
    """Agrupa fotos por el prefijo del archivo: moond3 y moond1 son la misma variante."""
    path = urlparse(source_url or "").path
    stem = Path(path).stem.lower()
    stem = re.sub(r"-\d+x\d+$", "", stem)
    previous = None
    while stem and stem != previous:
        previous = stem
        stem = re.sub(r"[-_]?\d+$", "", stem)
    return stem or "variante"


def _cluster_by_color(items: list[dict], threshold: float = 0.72) -> list[list[dict]]:
    clusters: list[list[dict]] = []
    hists: list[np.ndarray] = []
    for item in items:
        hist = _hsv_hist(product_region_crop(item["image"]))
        placed = False
        for index, other in enumerate(hists):
            if float(cv2.compareHist(hist, other, cv2.HISTCMP_CORREL)) >= threshold:
                clusters[index].append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])
            hists.append(hist)
    return clusters


def select_references_for_vision(references: list[tuple]) -> list[tuple]:
    """Una foto frontal por variante. No tira un grupo entero ni prefiere un broche."""
    prepared: list[dict] = []
    for item in references:
        ref_id = item[0]
        image = item[1]
        source = ""
        for part in item[2:]:
            if isinstance(part, str) and part.startswith(("http://", "https://")):
                source = part
                break
        if not source and len(item) > 2 and isinstance(item[2], str) and not item[2].startswith("/"):
            source = item[2]
        prepared.append(
            {
                "id": ref_id,
                "image": image,
                "source": source,
                "front": front_shot_score(image),
                "sharp": sharpness(image),
                "raw": item,
            }
        )
    if not prepared:
        return []
    grouped: dict[str, list[dict]] = {}
    unlabeled: list[dict] = []
    for item in prepared:
        key = variant_key(str(item["source"])) if item["source"] else ""
        if key and key not in {"variante", "portada"}:
            grouped.setdefault(key, []).append(item)
        elif key == "portada":
            grouped.setdefault("portada", []).append(item)
        else:
            unlabeled.append(item)
    if unlabeled:
        for index, cluster in enumerate(_cluster_by_color(unlabeled), start=1):
            grouped[f"color-{index}"] = cluster

    def _best(group: list[dict]) -> dict:
        return max(group, key=lambda item: (item["front"], item["sharp"]))

    chosen: list[dict] = []
    for key, group in grouped.items():
        if key == "portada":
            continue
        chosen.append(_best(group))
    if "portada" in grouped and len(chosen) < MAX_REFERENCE_SEND:
        chosen.append(_best(grouped["portada"]))

    leftovers = []
    chosen_ids = {item["id"] for item in chosen}
    for group in grouped.values():
        ranked = sorted(group, key=lambda item: (item["front"], item["sharp"]), reverse=True)
        for item in ranked[1:]:
            if item["id"] not in chosen_ids and item["front"] >= 0.55:
                leftovers.append(item)
    leftovers.sort(key=lambda item: (item["front"], item["sharp"]), reverse=True)
    for item in leftovers:
        if len(chosen) >= MAX_REFERENCE_SEND:
            break
        chosen.append(item)
        chosen_ids.add(item["id"])

    if len(chosen) > MAX_REFERENCE_SEND:
        # Nunca tires una variante: si hay más grupos que el tope, sube el envío.
        per_variant = []
        seen = set()
        for key, group in grouped.items():
            if key == "portada":
                continue
            best = _best(group)
            per_variant.append(best)
            seen.add(best["id"])
        chosen = per_variant[: max(MAX_REFERENCE_SEND, len(per_variant))]

    chosen.sort(key=lambda item: str(item["id"]))
    return [item["raw"] for item in chosen]


VISION_PROMPT = """Comparas fotos de la ficha de un producto con cuadros de un video de venta.
Cada foto de la ficha es una variante real que SÍ se vende. Un recorte ampliado acompaña a cada cuadro del video.
Responde SOLO un JSON válido, sin markdown, con esta forma:
{
  "match": true o false,
  "severity": "none" | "revisar" | "alto",
  "mismatches": [
    {
      "timestamp_s": número,
      "variant": "nombre corto de la variante vista en el video",
      "differences": ["detalle concreto observado"],
      "reason_es": "frase en español que nombre la variante, el segundo y qué difiere"
    }
  ],
  "notes": "observación breve en español"
}

Reglas:
- Compara el producto físico, no el fondo, la mano ni el texto publicitario de la foto.
- Empareja cada cuadro con la variante de la ficha del mismo color y acabado (caja, esfera, correa).
- Si el color y el tipo de variante del video coinciden con alguna foto de la ficha, ESA variante SÍ está listada. No digas que no está en la ficha.
- No declares "variante no listada" por un ángulo, un reflejo, un plano de grupo o porque no te enviaron un primer plano de estudio.
- Revisa detalles finos de la esfera o cara visible contra la foto de ESA variante: números o índices (por ejemplo 12/3/6/9), marcas de hora, anillo interior o minutero, subesferas o ventana de fecha solo si aparecen en la ficha o en el video, logotipo y su ortografía, agujas, bisel, caja y correa.
- Informa solo diferencias concretas que veas. No copies una lista genérica. Si la ficha no tiene subesferas ni fecha, no las inventes como defecto.
- El ángulo, el reflejo, un recorte o que no se lean números pequeños no bastan para declarar un desajuste.
- Si no puedes ver el producto con claridad, match=true, severity=none y explícalo en notes. No inventes un defecto.
- Si hay un desajuste real de diseño, match=false y severity=alto.
- reason_es debe parecerse a un aviso de ficha: el producto que aparece en el video difiere del que se vende en cuanto a [detalle concreto observado].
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


def _image_part(encoded: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}", "detail": "high"}}


def call_product_vision(references: list[tuple[str, np.ndarray]], frames: list[tuple[float, np.ndarray]]) -> dict:
    status = product_vision_status()
    if not status["available"]:
        return {"status": "unavailable", "detail": status["detail"], "payload": None}
    settings = get_settings()
    import httpx

    selected_refs = select_references_for_vision(references) if references else []
    content: list[dict] = [{"type": "text", "text": VISION_PROMPT}]
    sent_refs = 0
    for item in selected_refs:
        ref_id, image = item[0], item[1]
        encoded = _jpeg_b64(image)
        if not encoded:
            continue
        content.append({"type": "text", "text": f"Foto de referencia de la ficha ({ref_id}). Variante listada."})
        content.append(_image_part(encoded))
        sent_refs += 1
    sent_frames = 0
    for stamp, frame in frames[:MAX_FRAME_SEND]:
        encoded = _jpeg_b64(frame)
        if not encoded:
            continue
        content.append({"type": "text", "text": f"Cuadro del video en t={stamp:.2f}s."})
        content.append(_image_part(encoded))
        crop = product_region_crop(frame)
        crop_encoded = _jpeg_b64(crop, quality=90)
        if crop_encoded:
            content.append(
                {
                    "type": "text",
                    "text": (
                        f"Recorte ampliado del producto en t={stamp:.2f}s. "
                        "Úsalo para leer números, índices, anillo interior, logotipo y agujas."
                    ),
                }
            )
            content.append(_image_part(crop_encoded))
        sent_frames += 1
    if sent_refs == 0 or sent_frames == 0:
        return {"status": "error", "detail": "No se pudieron preparar las fotos para comparar.", "payload": None}
    model = product_vision_model()
    try:
        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": content}],
                "max_completion_tokens": 1200,
                "response_format": {"type": "json_object"},
            },
            timeout=180,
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
        "model": model,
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


def _mismatch_recommendation(stamp: float, differences: list[str]) -> str:
    detail = ", ".join(differences) if differences else "el diseño visible"
    extra = " Copia de la ficha exactamente esos detalles visibles." if differences else ""
    return (
        f"Corta o rehaz el tramo de {stamp:.1f} s. El producto tiene que verse igual que en las fotos de la ficha: "
        f"mismo {detail}.{extra} Usa una variante que sí esté en esa ficha."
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
                "recommendation": _mismatch_recommendation(stamp, differences),
                "confidence": 0.74,
                "confidence_basis": (
                    "0.74 fijo: el modelo de visión marcó un desajuste entre la ficha y un cuadro del video. "
                    "No es la probabilidad de una sanción."
                ),
                "metric_name": "desajustes_de_producto",
                "metric_value": len(mismatches),
                "metric_formula": (
                    "Si hay un desajuste de diseño, el módulo de producto fija un piso de riesgo. "
                    "No es una lectura del sistema de TikTok."
                ),
                "metrics": {"timestamp_s": round(stamp, 3), "differences": differences},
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
    loaded_refs: list[tuple] = []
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
        loaded_refs.append((ref_id, image, url, source_url))
        saved_refs.append({"id": ref_id, "url": url, "source_url": source_url, "label": "Foto de referencia"})
    chosen_frames = pick_representative_frames(frames)
    saved_frames = []
    for stamp, frame, score in chosen_frames:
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
    pair_refs = []
    for item in loaded_refs:
        pair_refs.append(item)
    # Empareja contra fotos frontales cuando existan; si no, usa todas.
    front_refs = [item for item in loaded_refs if front_shot_score(item[1]) >= 0.4]
    usable_refs = front_refs or pair_refs
    pairs = []
    frame_lookup = {round(stamp, 3): frame for stamp, frame, _score in chosen_frames}
    for frame_info in saved_frames:
        frame = frame_lookup.get(frame_info["t"])
        chosen = closest_reference(frame, usable_refs) if frame is not None else None
        if chosen is None:
            break
        ref_id, _image, ref_url = chosen[0], chosen[1], chosen[2]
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
    vision_refs = select_references_for_vision(loaded_refs)
    vision = (vision_fn or call_product_vision)(
        [(item[0], item[1], item[3] if len(item) > 3 else "") for item in vision_refs],
        [(stamp, frame) for stamp, frame, _score in chosen_frames],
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
        notes.append("La visión no marcó un desajuste de diseño entre la ficha y los cuadros revisados.")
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
