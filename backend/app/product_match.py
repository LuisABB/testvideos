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
MAX_FRAME_SEND = 12
DEFAULT_PRODUCT_VISION_MODEL = "gpt-5.4"


def product_vision_model() -> str:
    """Segundo juez de la ficha. gpt-5.4 por defecto."""
    from app.product_judges import judge_secondary_model

    return judge_secondary_model()


def product_vision_status() -> dict:
    from app.product_judges import judge_primary_model, judge_secondary_model

    settings = get_settings()
    primary = judge_primary_model()
    secondary = judge_secondary_model()
    if not settings.openai_api_key and not settings.anthropic_api_key:
        return {
            "available": False,
            "provider": "none",
            "model": secondary,
            "detail": (
                "Faltan ANTHROPIC_API_KEY y OPENAI_API_KEY. Se muestran las fotos de referencia "
                "junto a los cuadros del video y sigue la revisión local de la esfera. "
                "No se inventa una coincidencia de los jueces."
            ),
        }
    missing = []
    if not settings.anthropic_api_key:
        missing.append(f"Falta ANTHROPIC_API_KEY: no corre el juez principal ({primary}).")
    if not settings.openai_api_key:
        missing.append(f"Falta OPENAI_API_KEY: no corre el segundo juez ({secondary}).")
    detail = (
        f"Doble juez: {primary} y {secondary}. Cada cuadro se compara con la foto de la misma variante. "
        "Un cuadro se marca si cualquiera de los jueces, o la revisión local de la esfera, ve un desajuste."
    )
    if missing:
        detail += " " + " ".join(missing)
    return {
        "available": True,
        "provider": "dual",
        "model": primary,
        "detail": detail,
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


def _ref_source(item: tuple) -> str:
    for part in item[2:]:
        if isinstance(part, str) and part.startswith(("http://", "https://", "upload://")):
            return part
    if len(item) > 3 and isinstance(item[3], str) and item[3].startswith(("http://", "https://", "upload://")):
        return item[3]
    if len(item) > 2 and isinstance(item[2], str) and not str(item[2]).startswith("/"):
        if not _looks_like_variant_label(item[2]):
            return item[2]
    return ""


def _looks_like_variant_label(text: str) -> bool:
    folded = (text or "").strip().casefold()
    if not folded or folded.startswith(("http://", "https://", "upload://", "/")):
        return False
    tokens = ("azul", "dorado", "negro", "plateado", "plata", "oro", "blue", "gold", "black", "silver")
    return any(token in folded for token in tokens) or len(folded.split()) <= 4


def _ref_label(item: tuple) -> str:
    from app.variant_describe import is_listing_variant_label

    for part in reversed(item[2:]):
        if not isinstance(part, str) or not part.strip():
            continue
        if part.startswith(("http://", "https://", "upload://", "/")):
            continue
        if part in {"Foto de referencia", "Fotos de referencia"}:
            continue
        if is_listing_variant_label(part):
            return part.strip()
    return ""


def _hist_correl(left: np.ndarray | None, right: np.ndarray | None) -> float:
    if left is None or right is None:
        return 0.0
    value = float(cv2.compareHist(left, right, cv2.HISTCMP_CORREL))
    if np.isnan(value):
        return 0.0
    return value


def _hsv3_hist(image: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], mask, [18, 8, 8], [0, 180, 0, 256, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _lab_mean(image: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32)
    if mask is None:
        return lab.reshape(-1, 3).mean(axis=0)
    selected = mask > 0
    if not np.any(selected):
        return lab.reshape(-1, 3).mean(axis=0)
    return lab[selected].mean(axis=0)


def _lab_similarity(left: np.ndarray, right: np.ndarray) -> float:
    distance = float(np.linalg.norm(left.astype(np.float32) - right.astype(np.float32)))
    return max(0.0, 1.0 - distance / 80.0)


def _watch_center(image: np.ndarray) -> tuple[int, int, int]:
    height, width = image.shape[:2]
    circles = detect_dials(image)
    if circles:
        return circles[0]
    return width // 2, height // 2, max(8, int(min(height, width) * 0.28))


def _dial_and_case_masks(image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    height, width = image.shape[:2]
    x, y, radius = _watch_center(image)
    dial = np.zeros((height, width), dtype=np.uint8)
    case = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(dial, (x, y), max(4, int(radius * 0.70)), 255, -1)
    cv2.circle(case, (x, y), max(6, int(radius * 1.22)), 255, -1)
    cv2.circle(case, (x, y), max(4, int(radius * 0.88)), 0, -1)
    return dial, case


def _edge_orientation_ratio(image: np.ndarray) -> float:
    gray = _gray(image)
    vertical = float(np.mean(np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))))
    horizontal = float(np.mean(np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))))
    return vertical / max(horizontal, 1e-6)


def _circular_blobs(image: np.ndarray) -> list[tuple[int, int, int]]:
    """Manchas redondas tipo esfera. Sirve para portadas con varios relojes chicos."""
    if image is None or image.size == 0:
        return []
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    white = (hsv[:, :, 1] < 40) & (hsv[:, :, 2] > 200)
    mask = ((~white).astype(np.uint8)) * 255
    mask = cv2.medianBlur(mask, 5)
    contours, _unused = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    side = float(min(image.shape[:2]))
    found: list[tuple[int, int, int]] = []
    for contour in contours:
        area = float(cv2.contourArea(contour))
        if area < (side * 0.05) ** 2:
            continue
        (x, y), radius = cv2.minEnclosingCircle(contour)
        if radius < side * 0.045:
            continue
        circularity = area / max(np.pi * radius * radius, 1.0)
        if circularity < 0.55:
            continue
        found.append((int(round(x)), int(round(y)), int(round(radius))))
    found.sort(key=lambda item: item[2], reverse=True)
    return found


def is_spec_card(image: np.ndarray) -> bool:
    if image is None or image.size == 0:
        return False
    return _white_ratio(image) > 0.55 and _textiness(image) > 0.085 and _border_white_ratio(image) > 0.5


def is_clasp_photo(image: np.ndarray) -> bool:
    if image is None or image.size == 0:
        return False
    if is_spec_card(image):
        return False
    if front_shot_score(image) >= 0.4:
        return False
    return _edge_orientation_ratio(image) >= 2.4 and _white_ratio(image) < 0.35


def is_group_shot(image: np.ndarray, source_url: str = "") -> bool:
    """Plano con varios relojes o foto de portada / todas las variantes."""
    source = (source_url or "").lower()
    if source:
        key = variant_key(source) if source.startswith(("http://", "https://")) else ""
        stem = Path(urlparse(source).path).stem.lower() if "://" in source else Path(source).stem.lower()
        if key == "portada" or any(token in stem for token in ("portada", "grupo", "group", "variantes", "all-variant", "all_variant")):
            return True
    if image is None or image.size == 0:
        return False
    if is_spec_card(image) or is_clasp_photo(image):
        return False
    blobs = _circular_blobs(image)
    if len(blobs) >= 3:
        radii = [item[2] for item in blobs]
        if max(radii) <= 1.85 * max(min(radii), 1):
            return True
    circles = detect_dials(image)
    if len(circles) >= 3:
        radii = [item[2] for item in circles[:5]]
        if max(radii) <= 1.7 * max(min(radii), 1) and _edge_orientation_ratio(image) < 2.0:
            return True
    return False


def is_spec_or_clasp(image: np.ndarray) -> bool:
    """Broches, fichas de texto y fotos sin esfera visible."""
    if image is None or image.size == 0:
        return True
    if is_group_shot(image):
        return False
    if is_spec_card(image) or is_clasp_photo(image):
        return True
    if detect_dials(image) or _circular_blobs(image):
        return False
    if front_shot_score(image) < 0.18:
        return True
    return False


def dial_case_similarity(frame: np.ndarray, reference: np.ndarray) -> float:
    """Parecido de color de esfera y caja. Distingue plata/blanco de plata/negro."""
    frame_dial, frame_case = _dial_and_case_masks(frame)
    ref_dial, ref_case = _dial_and_case_masks(reference)
    dial = 0.58 * _lab_similarity(_lab_mean(frame, frame_dial), _lab_mean(reference, ref_dial))
    dial += 0.42 * _hist_correl(_hsv3_hist(frame, frame_dial), _hsv3_hist(reference, ref_dial))
    case = 0.58 * _lab_similarity(_lab_mean(frame, frame_case), _lab_mean(reference, ref_case))
    case += 0.42 * _hist_correl(_hsv3_hist(frame, frame_case), _hsv3_hist(reference, ref_case))
    crop = _hist_correl(_hsv_hist(product_region_crop(frame)), _hsv_hist(product_region_crop(reference)))
    return 0.50 * dial + 0.32 * case + 0.18 * max(0.0, crop)


def pairing_candidates(references: list[tuple]) -> list[tuple]:
    """Fotos útiles para el lado a lado: variantes, grupos y frontales. Quita broches y fichas."""
    if not references:
        return []
    chosen = []
    for item in references:
        image = _pair_image(item)
        source = _ref_source(item)
        if is_spec_or_clasp(image) and not is_group_shot(image, source):
            continue
        if is_group_shot(image, source) or detect_dials(image) or _circular_blobs(image) or front_shot_score(image) >= 0.4:
            chosen.append(item)
    return chosen or list(references)


def _rank_reference(frame: np.ndarray, item: tuple, frame_group: bool) -> tuple[float, float]:
    image = _pair_image(item)
    source = _ref_source(item)
    color = dial_case_similarity(frame, image)
    ref_group = is_group_shot(image, source)
    if frame_group and ref_group:
        color += 0.18
    elif frame_group and not ref_group:
        color -= 0.06
    elif (not frame_group) and ref_group:
        color -= 0.10
    return color, front_shot_score(image)


def closest_reference(frame: np.ndarray, references: list[tuple]) -> tuple | None:
    """Elige la foto de la misma variante. El frente solo desempata."""
    if not references:
        return None
    frame_group = is_group_shot(frame)
    ranked = []
    for item in references:
        color, front = _rank_reference(frame, item, frame_group)
        ranked.append((color, front, item))
    ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
    best_color, best_front, best = ranked[0]
    # Si el color empata, gana la foto más frontal.
    for color, front, item in ranked[1:]:
        if best_color - color > 0.035:
            break
        if front > best_front + 0.04:
            best_color, best_front, best = color, front, item
    return best


def matching_references_for_group(frame: np.ndarray, references: list[tuple], limit: int = 5) -> list[tuple]:
    """Variantes que se parecen a cada esfera de un plano de grupo."""
    circles = detect_dials(frame)
    if len(circles) < 2:
        circles = _circular_blobs(frame)
    if len(circles) < 2:
        return []
    singles = [item for item in references if not is_group_shot(_pair_image(item), _ref_source(item))]
    if not singles:
        return []
    matched: list[tuple] = []
    seen: set[str] = set()
    height, width = frame.shape[:2]
    for x, y, radius in circles[:8]:
        pad = int(radius * 1.25) + 4
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(width, x + pad), min(height, y + pad)
        crop = frame[y0:y1, x0:x1]
        if crop.size == 0:
            continue
        chosen = closest_reference(crop, singles)
        if chosen is None:
            continue
        ref_id = str(chosen[0])
        if ref_id in seen:
            continue
        seen.add(ref_id)
        matched.append(chosen)
        if len(matched) >= limit:
            break
    return matched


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


def _frame_motion(prev: np.ndarray | None, frame: np.ndarray) -> float:
    if prev is None or prev.shape != frame.shape:
        return 0.0
    left = cv2.cvtColor(prev, cv2.COLOR_BGR2GRAY)
    right = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(np.mean(cv2.absdiff(left, right)))


def pick_product_check_frames(
    frames: dict[float, np.ndarray],
    limit: int = MAX_FRAME_SEND,
    forced_times: list[float] | None = None,
) -> list[tuple[float, np.ndarray, float]]:
    """Elige primeros planos, transiciones y los cuadros que la esfera ya marcó.

    No se queda solo con un reparto uniforme: un alzado de medio segundo se
    pierde si solo se miran 2,0 s y 2,5 s.
    """
    scored: list[tuple[float, np.ndarray, float, float, float]] = []
    previous = None
    for stamp in sorted(frames):
        frame = frames[stamp]
        if frame is None or frame.size == 0:
            continue
        motion = _frame_motion(previous, frame)
        previous = frame
        scored.append((float(stamp), frame, sharpness(frame), closeup_score(frame), motion))
    if not scored:
        return []
    forced = {round(float(stamp), 3) for stamp in (forced_times or [])}
    chosen: list[tuple[float, np.ndarray, float, float, float]] = []

    def _add(item: tuple[float, np.ndarray, float, float, float], gap: float = 0.08) -> None:
        if any(abs(item[0] - other[0]) < gap for other in chosen):
            return
        chosen.append(item)

    for item in scored:
        if round(item[0], 3) in forced or any(abs(item[0] - stamp) < 0.06 for stamp in forced):
            _add(item, gap=0.05)

    motions = sorted(item[4] for item in scored)
    motion_cut = motions[max(0, int(len(motions) * 0.75))] if motions else 0.0
    transitions = [item for item in scored if item[4] >= max(6.0, motion_cut)]
    transitions.sort(key=lambda item: (item[4], item[3]), reverse=True)
    for item in transitions:
        if len(chosen) >= limit:
            break
        _add(item)

    closeups = sorted(scored, key=lambda item: (item[3], item[2]), reverse=True)
    for item in closeups:
        if len(chosen) >= limit:
            break
        _add(item, gap=0.28)

    # Completa con el reparto temporal para no dejar un tramo sin mirar.
    for item in pick_representative_frames(frames, limit=limit):
        if len(chosen) >= limit:
            break
        stamp, frame, sharp = item
        match = next((row for row in scored if abs(row[0] - stamp) < 1e-6), None)
        if match:
            _add(match, gap=0.28)

    chosen.sort(key=lambda item: item[0])
    return [(stamp, frame, sharp) for stamp, frame, sharp, _close, _motion in chosen[:limit]]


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
  "pairings": [
    {
      "timestamp_s": número,
      "reference_id": "id de la foto de referencia que mejor coincide",
      "reference_index": número (índice 0 de la lista de fotos enviada),
      "reference_ids": ["ids si el cuadro muestra varias variantes o un grupo"],
      "variant": "nombre corto de la variante o variantes vistas, con color de caja y de esfera",
      "group_shot": true o false
    }
  ],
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
- Para CADA cuadro enviado, llena pairings: qué foto de referencia coincide mejor por color de caja y color de esfera.
- Empareja cada cuadro con la variante de la ficha del mismo color y acabado (caja, esfera, correa). No uses siempre la misma foto frontal.
- Si el cuadro muestra varios relojes, group_shot=true: usa la foto de grupo o de todas las variantes, o lista en reference_ids las referencias que aparecen.
- Si el color y el tipo de variante del video coinciden con alguna foto de la ficha, ESA variante SÍ está listada. No digas que no está en la ficha.
- No declares "variante no listada" por un ángulo, un reflejo, un plano de grupo o porque no te enviaron un primer plano de estudio.
- Revisa detalles finos de la esfera o cara visible contra la foto de ESA variante: números o índices (por ejemplo 12/3/6/9), marcas de hora, anillo interior o minutero, subesferas o ventana de fecha solo si aparecen en la ficha o en el video, logotipo y su ortografía, agujas, bisel, caja y correa.
- No respondas solo un «coincide» global. Para cada primer plano, contesta sí o no, contra la foto de la misma variante y a la misma escala: ¿el logotipo se lee igual?, ¿el logotipo está alineado con el eje 12-6?, ¿están los números 12/3/6/9 en el mismo sitio?, ¿los índices tienen el mismo grosor y la misma cantidad?
- Si entre dos cuadros seguidos cambia el diseño de la esfera del mismo reloj, eso es un desajuste: el logotipo o los números se deformaron.
- Informa solo diferencias concretas que veas. No copies una lista genérica. Si la ficha no tiene subesferas ni fecha, no las inventes como defecto.
- El ángulo de la mano, el reflejo o un recorte no bastan para declarar un desajuste. Sí basta si el logotipo está deformado, girado respecto de la ficha, o si faltan los números que la ficha sí muestra.
- Si no puedes ver el producto con claridad, match=true, severity=none y explícalo en notes. No inventes un defecto.
- Si hay un desajuste real de diseño, match=false y severity=alto.
- reason_es debe parecerse a un aviso de ficha: la esfera del reloj que aparece en el video difiere de la foto del SKU en cuanto a [detalle concreto observado].
- timestamp_s es el segundo del cuadro del video donde se ve el desajuste o el emparejamiento.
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


def call_product_vision(
    references: list[tuple[str, np.ndarray]],
    frames: list[tuple[float, np.ndarray]],
    progress=None,
) -> dict:
    status = product_vision_status()
    if not status["available"]:
        return {"status": "unavailable", "detail": status["detail"], "payload": None, "judges": {}}
    from app.product_judges import run_dual_judges

    selected_refs = select_references_for_vision(references) if references else []
    chosen_frames = frames[:MAX_FRAME_SEND]
    if not selected_refs or not chosen_frames:
        return {"status": "error", "detail": "No se pudieron preparar las fotos para comparar.", "payload": None, "judges": {}}
    result = run_dual_judges(selected_refs, chosen_frames, pair_fn=closest_reference, progress=progress)
    result["detail"] = status["detail"] + " " + (result.get("detail") or "")
    return result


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


def findings_from_dial_spans(spans: list[dict], duration_s: float) -> list[dict]:
    findings = []
    for index, span in enumerate(spans, start=1):
        items = span.get("items") or []
        if not items:
            continue
        lead = items[0]
        start = min(max(0.0, float(span.get("start_s") or 0)), max(0.0, duration_s))
        end = min(max(start, float(span.get("end_s") or start)), max(0.0, duration_s))
        variant = str(lead.get("variant") or "reloj")
        differences = []
        for item in items:
            for part in item.get("comparison", {}).get("differences") or []:
                text = str(part).strip()
                if text and text not in differences:
                    differences.append(text)
        detail = ", ".join(differences) if differences else "el diseño de la esfera"
        reason = (
            f"La esfera del {variant} en el video difiere de la foto del SKU: {detail}. "
            f"Se ve entre {start:.1f} s y {end:.1f} s."
        )
        findings.append(
            {
                "id": f"product-dial-{index}",
                "module": "product",
                "type": "product_mismatch",
                "severity": "alto",
                "cuenta_en_riesgo": True,
                "start_s": round(start, 3),
                "end_s": round(end, 3),
                "title": "La esfera del video no coincide con la ficha",
                "reason": reason,
                "recommendation": (
                    f"Corta el tramo de {start:.1f} s a {end:.1f} s o regenera un plano continuo "
                    "en el que la esfera quede idéntica a la foto del SKU: logotipo legible, "
                    "números e índices en su sitio."
                ),
                "confidence": 0.82,
                "confidence_basis": (
                    "0.82 fijo: la esfera del video no coincide con la plantilla del logotipo y del 12 "
                    "de la foto del SKU. No es la probabilidad de una sanción."
                ),
                "metric_name": "desajustes_de_esfera",
                "metric_value": len(items),
                "metric_formula": (
                    "Se compara el logotipo y el 12 de cada primer plano con la foto del mismo SKU. "
                    "No es una lectura del sistema de TikTok."
                ),
                "metrics": {
                    "timestamp_s": round(start, 3),
                    "differences": differences or ["diseño de la esfera"],
                    "logo_score": lead.get("comparison", {}).get("logo_score"),
                    "twelve_score": lead.get("comparison", {}).get("twelve_score"),
                },
                "technical_severity": MATCH_RISK_ALTO,
                "technical_severity_basis": (
                    "Piso del módulo de producto cuando la esfera del video no copia la del SKU."
                ),
                "evidence": [],
                "_pair": {
                    "t": lead.get("t"),
                    "reference_id": lead.get("reference_id"),
                    "frame": lead.get("dial", {}).get("crop"),
                },
            }
        )
    return findings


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


UPLOADED_COMPARISON_NOTE = "La comparación se hizo contra las fotos de la ficha que subiste."
MIXED_COMPARISON_NOTE = (
    "La comparación se hizo contra las fotos del enlace y las fotos de la ficha que subiste."
)


def comparison_origin_note(reference_origin: str) -> str:
    if reference_origin == "upload":
        return UPLOADED_COMPARISON_NOTE
    if reference_origin == "mixed":
        return MIXED_COMPARISON_NOTE
    return ""


def _ref_url(item: tuple) -> str:
    if len(item) > 2 and isinstance(item[2], str) and item[2].startswith("/"):
        return item[2]
    return ""


def _pair_payload(chosen: tuple, frame_info: dict, extras: list[tuple] | None = None) -> dict:
    payload = {
        "reference_id": chosen[0],
        "reference_url": _ref_url(chosen) or (chosen[2] if len(chosen) > 2 else ""),
        "reference_label": _ref_label(chosen) or "Foto de referencia",
        "frame_url": frame_info["url"],
        "frame_label": "Cuadro del video",
        "t": frame_info["t"],
    }
    extra_items = extras or []
    if extra_items:
        payload["matching_reference_ids"] = [item[0] for item in extra_items]
        payload["matching_reference_urls"] = [_ref_url(item) or (item[2] if len(item) > 2 else "") for item in extra_items]
        payload["reference_label"] = "Fotos de referencia"
    return payload


def _lookup_reference(references: list[tuple], ref_id: str | None = None, index: int | None = None) -> tuple | None:
    if ref_id:
        wanted = str(ref_id).strip()
        for item in references:
            if str(item[0]) == wanted:
                return item
    if index is None:
        return None
    try:
        position = int(index)
    except (TypeError, ValueError):
        return None
    if 0 <= position < len(references):
        return references[position]
    if 1 <= position <= len(references):
        return references[position - 1]
    return None


def apply_vision_pairings(
    pairs: list[dict],
    payload: dict,
    references: list[tuple],
    sent_references: list[tuple],
    frames_by_t: dict[float, np.ndarray],
) -> list[dict]:
    """Usa el emparejamiento del modelo cuando nombra una foto conocida."""
    raw = payload.get("pairings") if isinstance(payload, dict) else None
    if not isinstance(raw, list) or not raw:
        return pairs
    by_id = {str(item[0]): item for item in references}
    updated = []
    for pair in pairs:
        stamp = float(pair.get("t") or 0)
        match = None
        best_delta = 0.55
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                other = float(item.get("timestamp_s"))
            except (TypeError, ValueError):
                continue
            delta = abs(other - stamp)
            if delta < best_delta:
                best_delta = delta
                match = item
        if match is None:
            updated.append(pair)
            continue
        chosen = _lookup_reference(references, match.get("reference_id"))
        if chosen is None:
            chosen = _lookup_reference(sent_references, match.get("reference_id"), match.get("reference_index"))
        extra_ids = match.get("reference_ids") if isinstance(match.get("reference_ids"), list) else []
        extras = []
        for extra_id in extra_ids:
            found = by_id.get(str(extra_id))
            if found is not None and (chosen is None or found[0] != chosen[0]):
                extras.append(found)
        group_shot = bool(match.get("group_shot"))
        frame = frames_by_t.get(round(stamp, 3))
        if chosen is None and frame is not None:
            chosen = closest_reference(frame, references)
        if chosen is None:
            updated.append(pair)
            continue
        if group_shot and frame is not None and not extras:
            extras = matching_references_for_group(frame, references)
        frame_info = {"url": pair["frame_url"], "t": pair["t"]}
        next_pair = _pair_payload(chosen, frame_info, extras if (group_shot or extras) else None)
        if pair.get("mismatch"):
            next_pair["mismatch"] = True
        updated.append(next_pair)
    return updated


def compare_product(
    references: list[tuple[str, Path, str]],
    frames: dict[float, np.ndarray],
    evidence_dir: Path,
    analysis_id: str,
    duration_s: float,
    product_url: str,
    vision_fn=None,
    reference_origin: str = "url",
    progress=None,
) -> dict:
    loaded_refs: list[tuple] = []
    saved_refs = []
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for item in references:
        ref_id, path, source_url = item[0], item[1], item[2] if len(item) > 2 else ""
        given_label = str(item[3]).strip() if len(item) > 3 else ""
        try:
            image = load_bgr(path)
        except ValueError:
            continue
        name = f"ref_{ref_id}.jpg"
        save_jpeg(image, evidence_dir / name, max_width=720)
        url = f"/api/analyses/{analysis_id}/evidence/{name}"
        loaded_refs.append((ref_id, image, url, source_url, given_label))
        from app.variant_describe import is_listing_variant_label

        label = given_label if is_listing_variant_label(given_label) else ""
        saved_refs.append(
            {
                "id": ref_id,
                "url": url,
                "source_url": source_url,
                "label": label or "Foto de referencia",
                "path": str(path),
            }
        )
    from app.dial_inspect import inspect_frames_against_skus, merge_mismatch_spans, side_by_side

    if progress:
        progress(0.05, f"Revisando la esfera contra la ficha (0/{max(1, len(frames))})")
    dial_scan = inspect_frames_against_skus(
        frames,
        loaded_refs,
        closest_reference,
        progress=progress,
    ) if loaded_refs else {
        "observations": [],
        "mismatches": [],
        "profiles": {},
    }
    dial_spans = merge_mismatch_spans(dial_scan.get("mismatches") or [])
    forced_times = [float(item["t"]) for item in dial_scan.get("mismatches") or []]
    chosen_frames = pick_product_check_frames(frames, forced_times=forced_times)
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
    usable_refs = pairing_candidates(loaded_refs)
    pairs = []
    frame_lookup = {round(stamp, 3): frame for stamp, frame, _score in chosen_frames}
    for frame_info in saved_frames:
        frame = frame_lookup.get(frame_info["t"])
        chosen = closest_reference(frame, usable_refs) if frame is not None else None
        if chosen is None:
            break
        extras = matching_references_for_group(frame, usable_refs) if frame is not None and is_group_shot(frame) else []
        if extras and is_group_shot(_pair_image(chosen), _ref_source(chosen)):
            pairs.append(_pair_payload(chosen, frame_info, extras))
        elif extras:
            group_refs = [item for item in usable_refs if is_group_shot(_pair_image(item), _ref_source(item))]
            primary = group_refs[0] if group_refs else chosen
            pairs.append(_pair_payload(primary, frame_info, extras))
        else:
            pairs.append(_pair_payload(chosen, frame_info))
    # Si la esfera ya se emparejó con su SKU, el lado a lado usa esa misma foto.
    observations = dial_scan.get("observations") or []
    if observations and pairs:
        for pair in pairs:
            stamp = float(pair.get("t") or 0)
            nearest = min(observations, key=lambda item: abs(float(item["t"]) - stamp))
            if abs(float(nearest["t"]) - stamp) > 0.06:
                continue
            chosen_ref = next((item for item in loaded_refs if str(item[0]) == str(nearest.get("reference_id"))), None)
            if chosen_ref is None:
                continue
            pair["reference_id"] = chosen_ref[0]
            pair["reference_url"] = chosen_ref[2]
            label_row = next((item for item in saved_refs if str(item["id"]) == str(chosen_ref[0])), None)
            pair["reference_label"] = (label_row or {}).get("label") or "Foto de referencia"
            pair.pop("matching_reference_ids", None)
            pair.pop("matching_reference_urls", None)
            if nearest.get("comparison", {}).get("mismatch"):
                pair["mismatch"] = True
    origin_note = comparison_origin_note(reference_origin)
    comparison = {
        "product_url": product_url,
        "references": saved_refs,
        "frames": saved_frames,
        "pairs": pairs,
        "caption": "Foto de referencia vs. Cuadro del video",
        "reference_origin": reference_origin,
    }
    if origin_note:
        comparison["origin_note"] = origin_note
    timeline = []
    for obs in dial_scan.get("observations") or []:
        ref = next((item for item in saved_refs if str(item["id"]) == str(obs.get("reference_id"))), None)
        timeline.append(
            {
                "t": obs.get("t"),
                "reference_id": obs.get("reference_id"),
                "variant": (ref or {}).get("label") if (ref or {}).get("label") not in {None, "", "Foto de referencia"} else "",
                "label": (ref or {}).get("label") if (ref or {}).get("label") not in {None, "", "Foto de referencia"} else "",
            }
        )
    comparison["variant_timeline"] = timeline
    from app.variant_describe import cache_file_for_path, describe_labeled_variants

    describe_items = []
    cache_path = None
    for ref, loaded in zip(saved_refs, loaded_refs):
        label = str(ref.get("label") or "")
        if label and label != "Foto de referencia":
            describe_items.append({"label": label, "image": loaded[1]})
        if cache_path is None and ref.get("path"):
            cache_path = cache_file_for_path(Path(ref["path"]))
    comparison["variant_descriptions"] = describe_labeled_variants(describe_items, cache_path=cache_path)
    if not loaded_refs:
        detail = "No se pudieron leer las fotos de referencia."
        return {
            "status": "error",
            "detail": detail,
            "risk_score": None,
            "category": None,
            "findings": [],
            "notes": [detail],
            "comparison": comparison,
            "formula": "Sin fotos legibles no hay puntuación de coincidencia.",
        }
    vision_refs = select_references_for_vision(loaded_refs)
    if progress:
        progress(0.72, "Revisando la esfera con los jueces (0/2)")
    vision = (vision_fn or (lambda refs, frames: call_product_vision(refs, frames, progress=progress)))(
        [(item[0], item[1], item[3] if len(item) > 3 else "") for item in vision_refs],
        [(stamp, frame) for stamp, frame, _score in chosen_frames],
    )
    comparison["vision"] = {"status": vision["status"], "detail": vision["detail"]}
    if vision.get("judges"):
        comparison["judges"] = vision["judges"]
    local_findings = findings_from_dial_spans(dial_spans, duration_s)
    if vision["status"] != "ok" or not vision.get("payload"):
        if local_findings:
            findings = local_findings
            for finding in findings:
                pair_info = finding.pop("_pair", {})
                stamp = float(pair_info.get("t") or finding["start_s"])
                nearest_frame = min(saved_frames, key=lambda item: abs(item["t"] - stamp), default=None)
                ref = next((item for item in loaded_refs if str(item[0]) == str(pair_info.get("reference_id"))), None)
                evidence = []
                if ref is not None:
                    evidence.append({"t": None, "url": ref[2]})
                if nearest_frame:
                    evidence.append({"t": nearest_frame["t"], "url": nearest_frame["url"]})
                    for pair in pairs:
                        if pair.get("frame_url") == nearest_frame["url"]:
                            pair["mismatch"] = True
                # Par lado a lado, como la prueba de TikTok.
                frame_img = frames.get(round(stamp, 3))
                if frame_img is None and frames:
                    nearest_t = min(frames, key=lambda item: abs(item - stamp))
                    frame_img = frames[nearest_t]
                if frame_img is not None and ref is not None:
                    pair_name = f"dial_pair_{int(round(stamp * 1000)):06d}.jpg"
                    save_jpeg(side_by_side(frame_img, ref[1]), evidence_dir / pair_name, max_width=960)
                    evidence.append({"t": stamp, "url": f"/api/analyses/{analysis_id}/evidence/{pair_name}"})
                finding["evidence"] = evidence
            from app.product_judges import annotate_pair_judges

            comparison["pairs"] = annotate_pair_judges(
                comparison.get("pairs") or [],
                findings,
                vision.get("judges"),
            )
            score, category = risk_from_findings(findings)
            detail = (
                "Revisión local de la esfera: logotipo, números e índices contra la foto del mismo SKU. "
                + vision["detail"]
            )
            notes = [detail]
            if origin_note:
                notes.insert(0, origin_note)
                detail = f"{origin_note} {detail}"
            return {
                "status": "ok",
                "detail": detail,
                "risk_score": score,
                "category": category,
                "findings": findings,
                "notes": notes,
                "comparison": comparison,
                "formula": (
                    f"Si la esfera no coincide con el SKU, el riesgo de producto es {MATCH_RISK_ALTO:.0f} "
                    "y pone piso al riesgo global. No es una probabilidad de sanción."
                ),
            }
        detail = vision["detail"]
        notes = [detail]
        if origin_note:
            detail = f"{origin_note} {detail}"
            notes = [origin_note, vision["detail"]]
        return {
            "status": vision["status"],
            "detail": detail,
            "risk_score": None,
            "category": None,
            "findings": [],
            "notes": notes,
            "comparison": comparison,
            "formula": "Sin comparación automática no hay puntuación de coincidencia. El riesgo visual no cambia.",
        }
    payload = vision["payload"]
    pairs = apply_vision_pairings(pairs, payload, loaded_refs, vision_refs, frame_lookup)
    comparison["pairs"] = pairs
    findings = findings_from_payload(payload, duration_s)
    # La visión global puede decir que coincide y aun así la esfera local no copia el SKU.
    if local_findings:
        findings = local_findings + findings
    for finding in findings:
        pair_info = finding.pop("_pair", None)
        stamp = float((pair_info or {}).get("t") or finding["start_s"])
        nearest_frame = min(saved_frames, key=lambda item: abs(item["t"] - stamp), default=None)
        evidence = []
        pair = next((item for item in pairs if nearest_frame and item["frame_url"] == nearest_frame["url"]), None)
        if pair:
            evidence.append({"t": None, "url": pair["reference_url"]})
            pair["mismatch"] = True
        elif pair_info and pair_info.get("reference_id"):
            ref = next((item for item in loaded_refs if str(item[0]) == str(pair_info["reference_id"])), None)
            if ref is not None:
                evidence.append({"t": None, "url": ref[2]})
        elif saved_refs:
            evidence.append({"t": None, "url": saved_refs[0]["url"]})
        if nearest_frame:
            evidence.append({"t": nearest_frame["t"], "url": nearest_frame["url"]})
        if pair_info and pair_info.get("reference_id"):
            ref = next((item for item in loaded_refs if str(item[0]) == str(pair_info["reference_id"])), None)
            frame_img = frames.get(round(stamp, 3))
            if frame_img is None and frames:
                nearest_t = min(frames, key=lambda item: abs(item - stamp))
                frame_img = frames[nearest_t]
            if frame_img is not None and ref is not None:
                pair_name = f"dial_pair_{int(round(stamp * 1000)):06d}.jpg"
                save_jpeg(side_by_side(frame_img, ref[1]), evidence_dir / pair_name, max_width=960)
                evidence.append({"t": stamp, "url": f"/api/analyses/{analysis_id}/evidence/{pair_name}"})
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
    from app.product_judges import annotate_pair_judges

    comparison["pairs"] = annotate_pair_judges(unique_pairs, local_findings, vision.get("judges"))
    score, category = risk_from_findings(findings)
    notes = [vision["detail"]]
    if origin_note:
        notes.insert(0, origin_note)
    if payload.get("notes"):
        notes.append(str(payload["notes"]))
    if not findings:
        notes.append("La visión no marcó un desajuste de diseño entre la ficha y los cuadros revisados.")
    detail = vision["detail"] if not origin_note else f"{origin_note} {vision['detail']}"
    return {
        "status": "ok",
        "detail": detail,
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
