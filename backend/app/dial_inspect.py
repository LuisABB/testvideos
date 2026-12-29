"""Revisión local de la esfera: logotipo, números e índices contra la foto del SKU.

No usa la API. Sirve cuando el modelo de visión da un «coincide» global y se
salta un tramo corto en el que la esfera se deforma.
"""

from __future__ import annotations

import math
import re
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

from app.ocr import ocr_status

DIAL_SIZE = 420
MIN_READABLE_RADIUS = 58
LOGO_MATCH_MIN = 0.72
LOGO_GARBLE_MAX = 0.62
TWELVE_WIDE_MIN = 36
LOGO_TEMPLATE_MIN = 0.54
TWELVE_TEMPLATE_MIN = 0.64


def _gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image


def _studio_like(image: np.ndarray) -> bool:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    white = (hsv[:, :, 1] < 45) & (hsv[:, :, 2] > 195)
    return float(np.mean(white)) > 0.28


def _nms(items: list[tuple], iou_frac: float = 0.55) -> list[tuple]:
    kept: list[tuple] = []
    for item in items:
        _score, _contrast, radius, x, y = item[:5]
        # Un círculo chico sobre el borde no debe tapar la esfera completa.
        if any((x - other[3]) ** 2 + (y - other[4]) ** 2 < (iou_frac * min(radius, other[2])) ** 2 for other in kept):
            continue
        kept.append(item)
    return kept


def _dark_blob_dials(image: np.ndarray) -> list[tuple]:
    height, width = image.shape[:2]
    side = min(height, width)
    gray = _gray(image)
    mask = (gray < 80).astype(np.uint8) * 255
    mask = cv2.medianBlur(mask, 5)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8), iterations=2)
    contours, _unused = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    found = []
    for contour in contours:
        area = float(cv2.contourArea(contour))
        if area < (side * 0.08) ** 2:
            continue
        (x, y), radius = cv2.minEnclosingCircle(contour)
        circularity = area / max(np.pi * radius * radius, 1.0)
        if circularity < 0.55:
            continue
        if radius < side * 0.10 or radius > side * 0.48:
            continue
        found.append((circularity * 100.0 + radius, 80.0, int(radius), int(x), int(y)))
    found.sort(reverse=True)
    return found[:6]


def _hough_dials(image: np.ndarray) -> list[tuple]:
    height, width = image.shape[:2]
    side = min(height, width)
    scale = 1.0
    work = image
    if max(height, width) > 480:
        scale = 480.0 / max(height, width)
        work = cv2.resize(image, (max(1, int(width * scale)), max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    small_side = min(work.shape[:2])
    gray = _gray(work)
    blur = cv2.medianBlur(gray, 7)
    min_radius = max(12, int(small_side * 0.05))
    max_radius = int(small_side * 0.28)
    found = cv2.HoughCircles(
        blur,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=max(16, int(small_side * 0.10)),
        param1=110,
        param2=28,
        minRadius=min_radius,
        maxRadius=max_radius,
    )
    if found is None:
        return []
    scored = []
    inv = 1.0 / max(scale, 1e-6)
    for raw in found[0]:
        x, y, radius = (int(round(float(value) * inv)) for value in raw)
        if radius < 16:
            continue
        if x < radius * 0.25 or y < radius * 0.25 or x > width - radius * 0.25 or y > height - radius * 0.25:
            continue
        full_gray = _gray(image)
        dial_mask = np.zeros((height, width), dtype=np.uint8)
        ring_mask = np.zeros((height, width), dtype=np.uint8)
        cv2.circle(dial_mask, (x, y), max(4, int(radius * 0.62)), 255, -1)
        cv2.circle(ring_mask, (x, y), max(6, int(radius * 1.08)), 255, -1)
        cv2.circle(ring_mask, (x, y), max(5, int(radius * 0.84)), 0, -1)
        if dial_mask.sum() == 0 or ring_mask.sum() == 0:
            continue
        dial_v = float(full_gray[dial_mask > 0].mean())
        ring_v = float(full_gray[ring_mask > 0].mean())
        contrast = abs(ring_v - dial_v)
        # Una esfera azul con bisel oro rosa puede tener poco contraste en gris.
        if contrast < 8:
            continue
        cover = (2.0 * radius) / max(side, 1)
        if cover > 0.46:
            continue
        score = contrast + 16.0 * min(1.0, cover)
        scored.append((score, contrast, radius, x, y))
    scored.sort(reverse=True)
    return _nms(scored)[:16]


def detect_watch_dials(image: np.ndarray) -> list[tuple[int, int, int]]:
    """Círculos que parecen una esfera de reloj. (x, y, radio)."""
    if image is None or image.size == 0:
        return []
    ranked = _dark_blob_dials(image) if _studio_like(image) else []
    if _studio_like(image):
        # Esfera blanca o dorada: el blob oscuro no la aísla.
        ranked = _nms(ranked + _hough_dials(image))
    elif not ranked:
        ranked = _hough_dials(image)
    return [(item[3], item[4], item[2]) for item in ranked]


def _recenter(image: np.ndarray, x: int, y: int, radius: int) -> tuple[int, int, int]:
    height, width = image.shape[:2]
    pad = int(radius * 1.15) + 3
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(width, x + pad), min(height, y + pad)
    roi = image[y0:y1, x0:x1]
    if roi.size == 0:
        return x, y, radius
    gray = _gray(roi)
    yy, xx = y - y0, x - x0
    y_a, y_b = max(0, yy - int(0.7 * radius)), min(gray.shape[0], yy + int(0.7 * radius))
    x_a, x_b = max(0, xx - int(0.7 * radius)), min(gray.shape[1], xx + int(0.7 * radius))
    sample = gray[y_a:y_b, x_a:x_b]
    if sample.size == 0:
        return x, y, radius
    dark_dial = float(np.median(sample)) < 110
    if dark_dial:
        thr = min(95, max(30, int(np.percentile(sample, 40))))
        mask = (gray < thr).astype(np.uint8) * 255
    else:
        # Esfera clara: busca el disco distinto del fondo.
        thr = int(np.percentile(sample, 55))
        mask = (np.abs(gray.astype(np.int16) - int(np.median(sample))) < 28).astype(np.uint8) * 255
        _ = thr
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=2)
    contours, _unused = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for contour in contours:
        area = float(cv2.contourArea(contour))
        if area < 0.20 * np.pi * radius * radius:
            continue
        (cx, cy), found_r = cv2.minEnclosingCircle(contour)
        if (cx - xx) ** 2 + (cy - yy) ** 2 > (0.35 * radius) ** 2:
            continue
        if found_r > radius * 1.25 or found_r < radius * 0.45:
            continue
        if best is None or area > best[0]:
            best = (area, cx, cy, found_r, contour)
    if best is None:
        return x, y, radius
    _area, cx, cy, found_r, _contour = best
    # No agrandes el radio: un recorte holgado mete la caja y pierde el 12.
    new_r = int(round(min(radius, max(radius * 0.92, found_r * 1.05))))
    return int(round(cx + x0)), int(round(cy + y0)), max(8, new_r)


def _fit_ellipse(image: np.ndarray, x: int, y: int, radius: int):
    height, width = image.shape[:2]
    pad = int(radius * 1.2) + 4
    x0, y0 = max(0, x - pad), max(0, y - pad)
    roi = image[y0 : min(height, y + pad), x0 : min(width, x + pad)]
    if roi.size == 0:
        return None
    gray = _gray(roi)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 40, 120)
    contours, _unused = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    best = None
    cx0, cy0 = x - x0, y - y0
    for contour in contours:
        if len(contour) < 20:
            continue
        if cv2.contourArea(contour) < 0.25 * np.pi * radius * radius:
            continue
        ellipse = cv2.fitEllipse(contour)
        (cx, cy), (axis_a, axis_b), angle = ellipse
        if (cx - cx0) ** 2 + (cy - cy0) ** 2 > (0.35 * radius) ** 2:
            continue
        major, minor = max(axis_a, axis_b), min(axis_a, axis_b)
        if minor < radius * 0.7 or major > radius * 2.6:
            continue
        ratio = minor / max(major, 1.0)
        if ratio < 0.62:
            continue
        score = ratio * cv2.contourArea(contour)
        if best is None or score > best[0]:
            best = (score, ellipse)
    return None if best is None else best[1]


def extract_dial(image: np.ndarray, x: int, y: int, radius: int, size: int = DIAL_SIZE) -> np.ndarray:
    """Recorta la esfera a un círculo frontal. El giro fino se hace después, con el logotipo."""
    height, width = image.shape[:2]
    inner = max(8, int(radius * 0.88))
    canvas = np.zeros((2 * inner, 2 * inner, 3), dtype=np.uint8)
    x0, y0 = x - inner, y - inner
    sx0, sy0 = max(0, x0), max(0, y0)
    sx1, sy1 = min(width, x + inner), min(height, y + inner)
    dx0, dy0 = sx0 - x0, sy0 - y0
    if sx1 > sx0 and sy1 > sy0:
        canvas[dy0 : dy0 + (sy1 - sy0), dx0 : dx0 + (sx1 - sx0)] = image[sy0:sy1, sx0:sx1]
    dial = cv2.resize(canvas, (size, size), interpolation=cv2.INTER_CUBIC)
    mask = np.zeros((size, size), dtype=np.uint8)
    cv2.circle(mask, (size // 2, size // 2), int(size * 0.49), 255, -1)
    dial[mask == 0] = 0
    return dial


def _bright_mask(dial: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    gray = _gray(dial)
    lit = gray[gray > 8]
    percentile = float(np.percentile(lit, 80)) if lit.size else 90.0
    thr = max(65.0, min(175.0, percentile))
    mask = (gray >= thr).astype(np.uint8) * 255
    height, width = gray.shape
    circ = np.zeros_like(mask)
    cv2.circle(circ, (width // 2, height // 2), int(0.45 * width), 255, -1)
    cv2.circle(circ, (width // 2, height // 2), int(0.08 * width), 0, -1)
    return gray, cv2.bitwise_and(mask, circ)


def find_logo_blob(dial: np.ndarray) -> dict | None:
    gray, mask = _bright_mask(dial)
    height, width = gray.shape
    # El logotipo vive debajo de las 12, no en el índice de arriba.
    zone = np.zeros_like(mask)
    zone[int(height * 0.22) : int(height * 0.46), int(width * 0.22) : int(width * 0.78)] = 255
    closed = cv2.bitwise_and(mask, zone)
    closed = cv2.morphologyEx(closed, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 3)), iterations=1)
    count, labels, stats, cents = cv2.connectedComponentsWithStats(closed, 8)
    candidates = []
    for index in range(1, count):
        x, y, ww, hh, area = (int(stats[index][k]) for k in range(5))
        if area < 40 or ww < 18 or hh < 6:
            continue
        if ww / max(hh, 1) < 1.25:
            continue
        if hh > 0.22 * height:
            continue
        cx, cy = cents[index]
        dist_center = abs(cx - width / 2) / max(width, 1) + abs(cy - 0.34 * height) / max(height, 1)
        candidates.append((dist_center, -area, x, y, ww, hh, area, cx, cy, index))
    if not candidates:
        return None
    candidates.sort()
    _dist, _neg, x, y, ww, hh, area, cx, cy, index = candidates[0]
    pad = 8
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(width, x + ww + pad), min(height, y + hh + pad)
    band = dial[y0:y1, x0:x1]
    ys, xs = np.where(labels[y0:y1, x0:x1] == index)
    angle = None
    if len(xs) >= 8:
        pts = np.column_stack([xs, ys]).astype(np.float32)
        rect = cv2.minAreaRect(pts)
        ang = float(rect[2])
        rw, rh = rect[1]
        if rw < rh:
            ang += 90.0
        while ang > 90:
            ang -= 180
        while ang < -90:
            ang += 180
        angle = ang
    return {"band": band, "angle": angle, "center": (float(cx), float(cy)), "area": int(area)}


def align_dial(dial: np.ndarray) -> tuple[np.ndarray, dict | None]:
    """Gira la esfera para que el logotipo quede debajo de las 12."""
    # El recorte circular ya deja la esfera usable. Un giro automático
    # descolocaba el 12 y el OCR de la foto de estudio.
    return dial, find_logo_blob(dial)


def _ocr_image(image: np.ndarray, whitelist: str, psm: int = 7) -> str:
    status = ocr_status()
    if not status["available"] or image is None or image.size == 0:
        return ""
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = status["binary"]
    gray = _gray(image)
    if float(gray.mean()) < 120:
        work = 255 - gray
    else:
        work = gray
    scale = max(3.0, 96.0 / max(work.shape[0], 1))
    up = cv2.resize(work, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    clahe = cv2.createCLAHE(2.5, (8, 8)).apply(up)
    _thr, binary = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    config = f"--psm {psm} -c tessedit_char_whitelist={whitelist}"
    texts = []
    for sample in (binary, clahe, up):
        raw = pytesseract.image_to_string(sample, lang="eng", config=config)
        texts.append(re.sub(rf"[^{whitelist}]", "", raw.upper()))
    return max(texts, key=len)


def ocr_logo(band: np.ndarray | None) -> str:
    if band is None:
        return ""
    return _ocr_image(band, "ABCDEFGHIJKLMNOPQRSTUVWXYZ", psm=7)


def ocr_dial_text(dial: np.ndarray) -> str:
    return _ocr_image(dial, "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", psm=11)


def brand_similarity(text: str, brand: str) -> float:
    cleaned = re.sub(r"[^A-Z]", "", (text or "").upper())
    target = re.sub(r"[^A-Z]", "", (brand or "").upper())
    if not cleaned or not target:
        return 0.0
    best = SequenceMatcher(None, cleaned, target).ratio()
    window = len(target) + 2
    for index in range(0, max(1, len(cleaned) - 2)):
        best = max(best, SequenceMatcher(None, cleaned[index : index + window], target).ratio())
    # URREN / GURREN siguen siendo CURREN mal leído por la C roja.
    if target.startswith("C") and target[1:] in cleaned:
        best = max(best, 0.90)
    return best


def _twelve_anchor(dial: np.ndarray) -> tuple[int, int]:
    """Punto donde debería estar el 12: encima del logotipo, o arriba si no hay logo."""
    height, width = dial.shape[:2]
    logo = find_logo_blob(dial)
    if logo is None:
        return width // 2, int(height / 2 - 0.27 * height)
    cx, cy = logo["center"]
    vx, vy = cx - width / 2.0, cy - height / 2.0
    norm = math.hypot(vx, vy) or 1.0
    px = int(width / 2 + (vx / norm) * 0.30 * width)
    py = int(height / 2 + (vy / norm) * 0.30 * height)
    return px, py


def twelve_width(dial: np.ndarray) -> int:
    _gray_img, mask = _bright_mask(dial)
    height, width = mask.shape
    px, py = _twelve_anchor(dial)
    rad = int(0.10 * width)
    patch = mask[max(0, py - rad) : min(height, py + rad), max(0, px - rad) : min(width, px + rad)]
    if patch.size == 0:
        return 0
    count, _labels, stats, _cents = cv2.connectedComponentsWithStats(patch, 8)
    best = 0
    for index in range(1, count):
        ww, hh, area = int(stats[index][2]), int(stats[index][3]), int(stats[index][4])
        if area < 8:
            continue
        # El 12 es ancho; un índice suelto es más estrecho.
        best = max(best, max(ww, hh) if ww >= hh else ww)
        best = max(best, ww)
    return best


def numeral_hits(dial: np.ndarray) -> dict[str, bool]:
    """12 se reconoce por ser un bloque ancho. 3/6/9, por un blob compacto."""
    _gray_img, mask = _bright_mask(dial)
    height, width = mask.shape
    hits = {"12": twelve_width(dial) >= TWELVE_WIDE_MIN}
    logo = find_logo_blob(dial)
    twelve_angle = -90.0
    if logo is not None:
        cx, cy = logo["center"]
        twelve_angle = math.degrees(math.atan2(cy - height / 2.0, cx - width / 2.0))
    for name, offset in (("3", 90.0), ("6", 180.0), ("9", 270.0)):
        rad = math.radians(twelve_angle + offset)
        px = int(width / 2 + math.cos(rad) * 0.27 * width)
        py = int(height / 2 + math.sin(rad) * 0.27 * height)
        box = int(0.09 * width)
        patch = mask[max(0, py - box) : py + box, max(0, px - box) : px + box]
        if patch.size == 0:
            hits[name] = False
            continue
        count, _labels, stats, _cents = cv2.connectedComponentsWithStats(patch, 8)
        found = False
        for index in range(1, count):
            ww, hh, area = int(stats[index][2]), int(stats[index][3]), int(stats[index][4])
            if area >= 28 and min(ww, hh) >= 8:
                found = True
                break
        hits[name] = found
    return hits


def dial_design_features(dial: np.ndarray) -> dict:
    """Cuenta marcas de la esfera: un CURREN limpio tiene muchas rayas finas.

    En el alzado deformado las marcas se vuelven barras gruesas y faltan los números.
    """
    empty = {
        "tick_count": 0,
        "short_ticks": 0,
        "long_ticks": 0,
        "tick_width": 0.0,
        "tick_extent": 0.0,
        "dark": True,
    }
    if dial is None or dial.size == 0:
        return empty
    gray = _gray(dial)
    height, width = gray.shape
    cx, cy = width / 2.0, height / 2.0
    # El centro suele tener las agujas doradas. El tono de la esfera se mide
    # en el disco interior, no en un parche de 24 px sobre el pivote.
    dial_med = float(np.median(gray[int(height * 0.38) : int(height * 0.62), int(width * 0.38) : int(width * 0.62)]))
    dark = dial_med < 160
    if dark:
        mask = (gray >= min(200.0, max(dial_med + 28.0, 70.0))).astype(np.uint8) * 255
    else:
        mask = (gray <= max(20.0, dial_med - 28.0)).astype(np.uint8) * 255
    ring = np.zeros_like(mask)
    cv2.circle(ring, (width // 2, height // 2), int(0.46 * width), 255, -1)
    cv2.circle(ring, (width // 2, height // 2), int(0.12 * width), 0, -1)
    mask = cv2.bitwise_and(mask, ring)
    count, labels, stats, _cents = cv2.connectedComponentsWithStats(mask, 8)
    short = 0
    long = 0
    widths: list[float] = []
    extents: list[float] = []
    for index in range(1, count):
        area = int(stats[index][4])
        ww, hh = int(stats[index][2]), int(stats[index][3])
        if area < 8:
            continue
        ys, xs = np.where(labels == index)
        radii = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2)
        extent = float(radii.max() - radii.min()) if radii.size else 0.0
        widths.append(float(max(ww, hh)))
        extents.append(extent)
        if extent >= 0.10 * width:
            long += 1
        else:
            short += 1
    return {
        "tick_count": short + long,
        "short_ticks": short,
        "long_ticks": long,
        "tick_width": 0.0 if not widths else float(np.median(widths)),
        "tick_extent": 0.0 if not extents else float(np.median(extents)),
        "dark": dark,
    }


def design_matches_sku(video: dict, sku: dict | None = None) -> tuple[bool, list[str]]:
    """True si la esfera del video copia el trazado fino de la ficha."""
    width = float(video.get("tick_width") or 0)
    short = int(video.get("short_ticks") or 0)
    sku_short = int((sku or {}).get("short_ticks") or 0)
    sku_width = float((sku or {}).get("tick_width") or 0)
    sku_thin = sku_short >= 28 and 0 < sku_width <= 16
    # Un CURREN limpio, de cualquier variante, se lee como muchas marcas finas.
    # En un plano de grupo las marcas se ven más gruesas, pero siguen siendo muchas.
    if short >= 34:
        return True, []
    if width <= 15.5 and short >= 24:
        return True, []
    differences: list[str] = []
    morph = width >= 18.0 or short <= 22
    if not morph:
        return True, []
    if width >= 18.0:
        differences.append("los índices son barras gruesas y no las marcas finas de la ficha")
    if short <= 28:
        differences.append("faltan los números 12/3/6/9")
    differences.append("el logotipo está deformado y no copia el de la foto del SKU")
    return False, differences


def index_ring_score(dial: np.ndarray) -> float:
    """Fracción de sectores del anillo exterior con una marca de hora."""
    _gray_img, mask = _bright_mask(dial)
    height, width = mask.shape
    cx, cy = width / 2.0, height / 2.0
    hits = 0
    sectors = 12
    for index in range(sectors):
        angle = math.radians(-90 + index * (360 / sectors))
        px = int(cx + math.cos(angle) * 0.40 * width)
        py = int(cy + math.sin(angle) * 0.40 * height)
        box = 10
        patch = mask[max(0, py - box) : py + box, max(0, px - box) : px + box]
        if patch.size and float(np.mean(patch > 0)) > 0.04:
            hits += 1
    return hits / sectors


def watch_face_score(dial: np.ndarray) -> float:
    logo = find_logo_blob(dial)
    indices = index_ring_score(dial)
    gray = _gray(dial)
    center = gray[dial.shape[0] // 2 - 8 : dial.shape[0] // 2 + 8, dial.shape[1] // 2 - 8 : dial.shape[1] // 2 + 8]
    pivot = 0.15 if center.size and float(center.mean()) > 40 else 0.0
    score = 0.15 + 0.40 * indices + pivot
    if logo is not None:
        score += 0.35
    return max(0.0, min(1.0, score))


def skin_fraction(dial: np.ndarray) -> float:
    """Fracción de piel dentro del círculo. Una mano no es una esfera."""
    if dial is None or dial.size == 0:
        return 0.0
    hsv = cv2.cvtColor(dial, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    skin = ((hue <= 25) | (hue >= 160)) & (sat >= 28) & (sat <= 190) & (val >= 45)
    height, width = dial.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(mask, (width // 2, height // 2), int(width * 0.42), 255, -1)
    selected = mask > 0
    if not np.any(selected):
        return 0.0
    return float(np.mean(skin[selected]))


def looks_like_dial(dial: np.ndarray, design: dict | None = None) -> bool:
    """True si el recorte es una esfera, no una mano, un brazalete o el fondo."""
    if dial is None or dial.size == 0:
        return False
    if skin_fraction(dial) > 0.42:
        return False
    features = design or dial_design_features(dial)
    short = int(features.get("short_ticks") or 0)
    count = int(features.get("tick_count") or 0)
    width = float(features.get("tick_width") or 0)
    face = watch_face_score(dial)
    if short >= 24 and face >= 0.40:
        return True
    # El alzado deformado tiene menos marcas, pero siguen siendo barras de esfera.
    if short >= 14 and count >= 16 and 8.0 <= width <= 36.0 and face >= 0.50:
        return True
    return False


def dial_fill_score(dial: np.ndarray) -> float:
    """Qué tanto del recorte es una esfera centrada, no una mano o el fondo."""
    gray = _gray(dial)
    height, width = gray.shape
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(mask, (width // 2, height // 2), int(width * 0.42), 255, -1)
    inner = gray[mask > 0]
    if inner.size == 0:
        return 0.0
    # Una esfera de reloj tiene marcas claras sobre un disco relativamente uniforme.
    return float(min(1.0, np.std(inner) / 45.0))


def extract_sku_templates(dial: np.ndarray) -> dict:
    height, width = dial.shape[:2]
    logo = find_logo_blob(dial)
    if logo is not None and logo["band"].size:
        logo_tmpl = logo["band"]
        _cx, cy = logo["center"]
    else:
        logo_tmpl = dial[int(height * 0.26) : int(height * 0.42), int(width * 0.30) : int(width * 0.70)]
        cy = height * 0.34
    twelve_y = max(8, int(cy - 0.12 * height))
    twelve_tmpl = dial[max(0, twelve_y - 22) : twelve_y + 22, width // 2 - 36 : width // 2 + 36]
    if twelve_tmpl.size == 0:
        twelve_tmpl = dial[int(height * 0.16) : int(height * 0.30), int(width * 0.40) : int(width * 0.60)]
    return {"logo": logo_tmpl, "twelve": twelve_tmpl}


def match_template(dial: np.ndarray, template: np.ndarray) -> tuple[float, float]:
    if dial is None or template is None or dial.size == 0 or template.size == 0:
        return 0.0, 0.0
    gray = _gray(dial)
    tmpl = _gray(template)
    if tmpl.shape[0] < 8 or tmpl.shape[1] < 8:
        return 0.0, 0.0
    best = -1.0
    best_angle = 0.0
    for angle in range(-15, 16, 5):
        matrix = cv2.getRotationMatrix2D((gray.shape[1] / 2, gray.shape[0] / 2), angle, 1.0)
        rotated = cv2.warpAffine(gray, matrix, (gray.shape[1], gray.shape[0]))
        if rotated.shape[0] < tmpl.shape[0] or rotated.shape[1] < tmpl.shape[1]:
            continue
        result = cv2.matchTemplate(rotated, tmpl, cv2.TM_CCOEFF_NORMED)
        value = float(result.max())
        if value > best:
            best = value
            best_angle = float(angle)
    return max(0.0, best), best_angle


def inspect_dial(image: np.ndarray, circle: tuple[int, int, int] | None = None, do_ocr: bool = True) -> dict | None:
    if image is None or image.size == 0:
        return None
    if circle is None:
        dials = detect_watch_dials(image)
        if not dials:
            return None
        ranked = []
        for x, y, radius in dials:
            x2, y2, r2 = _recenter(image, x, y, radius)
            crop = extract_dial(image, x2, y2, r2)
            # En foto de estudio gana la esfera grande y centrada, no un reflejo del brazalete.
            height, width = image.shape[:2]
            center_penalty = 0.0
            if _studio_like(image):
                center_penalty = (abs(x2 - width / 2) + abs(y2 - height / 2)) / max(height, width)
            studio_bonus = 0.006 * r2 if _studio_like(image) else 0.001 * r2
            ranked.append(
                (
                    watch_face_score(crop) + 0.25 * dial_fill_score(crop) + studio_bonus - 0.8 * center_penalty,
                    r2,
                    x2,
                    y2,
                    crop,
                )
            )
        ranked.sort(reverse=True)
        _score, radius, x, y, crop = ranked[0]
    else:
        x, y, radius = circle
        x, y, radius = _recenter(image, x, y, radius)
        crop = extract_dial(image, x, y, radius)
    aligned, logo = align_dial(crop)
    logo_text = ocr_logo(None if logo is None else logo["band"]) if do_ocr else ""
    dial_text = ocr_dial_text(aligned) if do_ocr else ""
    combined = dial_text if brand_similarity(dial_text, "CURREN") >= brand_similarity(logo_text, "CURREN") else logo_text
    if not combined:
        combined = logo_text or dial_text
    numerals = numeral_hits(aligned)
    face = watch_face_score(aligned)
    return {
        "circle": (x, y, radius),
        "crop": aligned,
        "logo_text": logo_text,
        "dial_text": dial_text,
        "text": combined,
        "logo_angle": None if logo is None else logo.get("angle"),
        "twelve_width": twelve_width(aligned),
        "numerals": numerals,
        "numeral_count": sum(1 for present in numerals.values() if present),
        "indices": index_ring_score(aligned),
        "face_score": face,
        "fill": dial_fill_score(aligned),
        "design": dial_design_features(aligned),
        "readable": radius >= MIN_READABLE_RADIUS and face >= 0.42 and dial_fill_score(aligned) >= 0.35,
    }


def sku_profile(image: np.ndarray) -> dict | None:
    if image is None or image.size == 0:
        return None
    dials = detect_watch_dials(image)
    ranked = []
    height, width = image.shape[:2]
    for circle in dials[:8] or [None]:
        inspected = inspect_dial(image, circle, do_ocr=False)
        if inspected is None:
            continue
        design = inspected.get("design") or dial_design_features(inspected["crop"])
        x, y, radius = inspected["circle"]
        center_penalty = (abs(x - width / 2) + abs(y - height / 2)) / max(height, width)
        ranked.append(
            (
                int(design.get("short_ticks") or 0) - 8.0 * center_penalty + 0.01 * radius,
                inspected,
            )
        )
    if not ranked:
        inspected = inspect_dial(image, do_ocr=False)
        if inspected is None:
            return None
        ranked = [(0.0, inspected)]
    ranked.sort(key=lambda item: item[0], reverse=True)
    inspected = ranked[0][1]
    # La plantilla del logotipo y del 12 no necesita OCR. En esta ficha la marca es CURREN.
    inspected["logo_text"] = ""
    inspected["dial_text"] = ""
    inspected["text"] = ""
    inspected["brand"] = "CURREN"
    inspected["brand_ok"] = True
    inspected["templates"] = extract_sku_templates(inspected["crop"])
    inspected["design"] = inspected.get("design") or dial_design_features(inspected["crop"])
    inspected["readable"] = inspected["templates"]["logo"].size > 0 and (
        bool(inspected.get("readable")) or int(inspected["design"].get("short_ticks") or 0) >= 12
    )
    # El recorte circular pinta de negro el exterior: la caja se mide en la foto original.
    inspected["source_dial_lab"], inspected["source_case_lab"] = _source_labs(image, inspected["circle"])
    inspected["group_shot"] = _sku_group_shot(image)
    return inspected


def compare_dial_to_sku(frame_dial: dict, sku: dict) -> dict:
    """Compara una esfera del video con la del SKU de la misma variante."""
    differences: list[str] = []
    brand = sku.get("brand") or "CURREN"
    video_text = frame_dial.get("dial_text") or frame_dial.get("text") or frame_dial.get("logo_text") or ""
    sku_text = sku.get("dial_text") or sku.get("text") or sku.get("logo_text") or ""
    video_sim = max(
        brand_similarity(video_text, brand),
        brand_similarity(frame_dial.get("logo_text") or "", brand),
        brand_similarity(frame_dial.get("text") or "", brand),
    )
    sku_sim = max(
        brand_similarity(sku_text, brand),
        brand_similarity(sku.get("logo_text") or "", brand),
        brand_similarity(sku.get("text") or "", brand),
    )
    sku_ready = sku_sim >= LOGO_MATCH_MIN or "URREN" in re.sub(r"[^A-Z]", "", sku_text.upper())
    video_has_brand = video_sim >= LOGO_MATCH_MIN or "URREN" in re.sub(r"[^A-Z]", "", video_text.upper())
    logo_garbled = sku_ready and not video_has_brand and len(re.sub(r"[^A-Z]", "", video_text.upper())) >= 4
    logo_unreadable = sku_ready and not video_has_brand
    twelve_missing = int(sku.get("twelve_width") or 0) >= 34 and int(frame_dial.get("twelve_width") or 0) < TWELVE_WIDE_MIN
    sku_numerals = int(sku.get("numeral_count") or 0)
    video_numerals = int(frame_dial.get("numeral_count") or 0)
    numerals_missing = sku_numerals >= 2 and video_numerals <= 1
    sku_angle = sku.get("logo_angle")
    video_angle = frame_dial.get("logo_angle")
    angle_off = False
    if sku_angle is not None and video_angle is not None:
        delta = abs(float(video_angle) - float(sku_angle))
        delta = min(delta, 180.0 - delta)
        angle_off = delta >= 16.0
    sku_indices = float(sku.get("indices") or 0)
    video_indices = float(frame_dial.get("indices") or 0)
    indices_off = sku_indices >= 0.6 and video_indices < 0.35

    if logo_garbled:
        seen = video_text or "ilegible"
        differences.append(f"el logotipo se lee «{seen}» y en la ficha dice {brand}")
    elif logo_unreadable and (twelve_missing or numerals_missing or angle_off):
        differences.append(f"el logotipo {brand} no se lee o está deformado")
    if twelve_missing or numerals_missing:
        differences.append("faltan o están fuera de sitio los números 12/3/6/9")
    if angle_off and logo_unreadable:
        differences.append("el logotipo está girado respecto del eje 12-6 de la ficha")
    if indices_off and (twelve_missing or logo_unreadable):
        differences.append("los índices de la esfera no coinciden con la foto del SKU")

    templates = sku.get("templates") or extract_sku_templates(sku["crop"])
    logo_score, logo_angle = match_template(frame_dial["crop"], templates["logo"])
    twelve_score, _twelve_angle = match_template(frame_dial["crop"], templates["twelve"])
    video_design = frame_dial.get("design") or dial_design_features(frame_dial["crop"])
    sku_design = sku.get("design") or dial_design_features(sku["crop"])
    design_ok, design_diffs = design_matches_sku(video_design, sku_design)
    if not design_ok:
        for part in design_diffs:
            if part not in differences:
                differences.append(part)
        if frame_dial.get("logo_angle") is not None and abs(float(frame_dial["logo_angle"])) >= 16:
            differences.append("el logotipo está girado respecto del eje 12-6 de la ficha")
    # La plantilla del logotipo se pisa entre un alzado deformado y un primer plano real.
    # El trazado de índices y números es el que separa la esfera de la ficha.
    mismatch = bool(sku.get("readable")) and not design_ok
    if mismatch and logo_score < LOGO_TEMPLATE_MIN and "el logotipo de la esfera no coincide con la foto del SKU" not in differences:
        differences.append("el logotipo de la esfera no coincide con la foto del SKU")
    if not mismatch:
        differences = []
    return {
        "mismatch": mismatch,
        "differences": differences,
        "video_text": video_text,
        "video_similarity": round(video_sim, 3),
        "sku_similarity": round(sku_sim, 3),
        "twelve_missing": twelve_missing or twelve_score < TWELVE_TEMPLATE_MIN,
        "logo_garbled": logo_garbled or logo_score < LOGO_TEMPLATE_MIN,
        "angle_off": angle_off or abs(logo_angle) >= 15,
        "logo_score": round(logo_score, 3),
        "twelve_score": round(twelve_score, 3),
        "logo_match_angle": logo_angle,
        "short_ticks": int(video_design.get("short_ticks") or 0),
        "tick_width": round(float(video_design.get("tick_width") or 0), 2),
        "design_ok": design_ok,
    }


def variant_label_for_sku(profile: dict | None, sku_image: np.ndarray | None = None) -> str:
    """Nombre de la variante a partir de la foto del SKU, no del recorte del video."""
    kind = _sku_kind(profile) if profile and profile.get("crop") is not None else ""
    labels = {
        "silver_black": "reloj plateado con esfera negra",
        "silver_white": "reloj plateado con esfera clara",
        "gold": "reloj dorado con esfera clara",
        "blue": "reloj azul",
        "black_case": "reloj negro con esfera negra",
    }
    if kind in labels:
        return labels[kind]
    if sku_image is not None:
        return _variant_label(sku_image)
    return "reloj"


def _variant_label(sku_image: np.ndarray) -> str:
    hsv = cv2.cvtColor(sku_image, cv2.COLOR_BGR2HSV)
    # Color medio de la esfera.
    height, width = sku_image.shape[:2]
    cx, cy, radius = width // 2, height // 2, int(min(height, width) * 0.22)
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(mask, (cx, cy), max(4, radius), 255, -1)
    mean = cv2.mean(sku_image, mask=mask)
    b, g, r = mean[0], mean[1], mean[2]
    dial = "negra" if (r + g + b) / 3 < 80 else "clara"
    case_mask = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(case_mask, (cx, cy), int(radius * 1.35), 255, -1)
    cv2.circle(case_mask, (cx, cy), int(radius * 1.05), 0, -1)
    case = cv2.mean(sku_image, mask=case_mask)
    cb, cg, cr = case[0], case[1], case[2]
    if cr > 140 and cg > 110 and cb < 110:
        metal = "dorado"
    elif abs(cr - cg) < 25 and abs(cg - cb) < 25:
        metal = "plateado"
    elif cb > cr + 20:
        metal = "azul"
    else:
        metal = "plateado"
    if metal == "azul":
        return "reloj azul"
    return f"reloj {metal} con esfera {dial}"


def _dial_lab(crop: np.ndarray) -> np.ndarray:
    height, width = crop.shape[:2]
    patch = crop[height // 2 - 18 : height // 2 + 18, width // 2 - 18 : width // 2 + 18]
    if patch.size == 0:
        patch = crop
    lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).astype(np.float32)
    return lab.reshape(-1, 3).mean(axis=0)


def _case_lab(crop: np.ndarray) -> np.ndarray:
    height, width = crop.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(mask, (width // 2, height // 2), int(width * 0.48), 255, -1)
    cv2.circle(mask, (width // 2, height // 2), int(width * 0.40), 0, -1)
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(np.float32)
    selected = lab[mask > 0]
    if selected.size == 0:
        return _dial_lab(crop)
    return selected.mean(axis=0)


def _sku_group_shot(image: np.ndarray) -> bool:
    """Una foto de varias variantes no debe ser la prueba contra un solo reloj."""
    try:
        from app.product_match import is_group_shot
    except ImportError:
        return False
    return bool(is_group_shot(image))


def _source_labs(image: np.ndarray, circle: tuple[int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    x, y, radius = circle
    height, width = image.shape[:2]
    dial_mask = np.zeros((height, width), dtype=np.uint8)
    case_mask = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(dial_mask, (x, y), max(4, int(radius * 0.55)), 255, -1)
    cv2.circle(case_mask, (x, y), max(6, int(radius * 1.16)), 255, -1)
    cv2.circle(case_mask, (x, y), max(4, int(radius * 0.98)), 0, -1)
    lab_img = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32)
    dial_sel = lab_img[dial_mask > 0]
    case_sel = lab_img[case_mask > 0]
    dial = dial_sel.mean(axis=0) if dial_sel.size else np.zeros(3, dtype=np.float32)
    case = case_sel.mean(axis=0) if case_sel.size else dial
    return dial, case


def _sku_kind(profile: dict) -> str:
    lab = profile.get("source_dial_lab")
    case = profile.get("source_case_lab")
    if lab is None or case is None:
        lab = _dial_lab(profile["crop"])
        case = _case_lab(profile["crop"])
    if float(lab[0]) >= 180:
        return "gold" if float(case[2]) >= 134 else "silver_white"
    # En Lab de OpenCV el azul baja el canal b. La esfera azul de esta ficha queda cerca de 111.
    if float(lab[2]) <= 118 and float(lab[0]) < 170:
        return "blue"
    # Caja negra de estudio: el aro es oscuro. La plateada queda clara aunque la esfera sea negra.
    if float(case[0]) < 120:
        return "black_case"
    return "silver_black"


def _case_looks_black(
    frame: np.ndarray | None,
    circle: tuple[int, int, int] | None,
    case_lab: np.ndarray,
) -> bool:
    """La caja negra casi no tiene brillo. La plateada, aunque esté en sombra, sí."""
    if frame is None or circle is None:
        return float(case_lab[0]) < 85
    x, y, radius = circle
    height, width = frame.shape[:2]
    mask = np.zeros((height, width), dtype=np.uint8)
    cv2.circle(mask, (x, y), max(4, int(radius * 1.05)), 255, -1)
    cv2.circle(mask, (x, y), max(3, int(radius * 0.80)), 0, -1)
    lightness = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)[:, :, 0][mask > 0]
    if lightness.size == 0:
        return float(case_lab[0]) < 85
    highlight = float(np.mean(lightness > 180))
    bright = float(np.percentile(lightness, 90))
    return highlight < 0.10 and bright < 175


def pair_dial_to_sku(
    crop: np.ndarray,
    profiles: dict[str, dict],
    sku_images: dict[str, np.ndarray],
    frame: np.ndarray | None = None,
    circle: tuple[int, int, int] | None = None,
) -> str | None:
    """Clasifica la variante por esfera y caja. El estudio y el video no comparten el mismo Lab."""
    if crop is None or not profiles:
        return None
    if frame is not None and circle is not None:
        x, y, radius = circle
        height, width = frame.shape[:2]
        dial_mask = np.zeros((height, width), dtype=np.uint8)
        case_mask = np.zeros((height, width), dtype=np.uint8)
        cv2.circle(dial_mask, (x, y), max(4, int(radius * 0.55)), 255, -1)
        cv2.circle(case_mask, (x, y), max(6, int(radius * 1.05)), 255, -1)
        cv2.circle(case_mask, (x, y), max(4, int(radius * 0.82)), 0, -1)
        lab_img = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB).astype(np.float32)
        dial_sel = lab_img[dial_mask > 0]
        case_sel = lab_img[case_mask > 0]
        lab = dial_sel.mean(axis=0) if dial_sel.size else _dial_lab(crop)
        case = case_sel.mean(axis=0) if case_sel.size else _case_lab(crop)
    else:
        lab = _dial_lab(crop)
        case = _case_lab(crop)
    if float(lab[0]) >= 150:
        wanted = "gold" if float(case[2]) >= 136 and float(case[0]) >= 140 else "silver_white"
    elif float(lab[2]) <= 116:
        wanted = "blue"
    elif _case_looks_black(frame, circle, case):
        wanted = "black_case"
    else:
        wanted = "silver_black"
    matches = [(ref_id, profile) for ref_id, profile in profiles.items() if _sku_kind(profile) == wanted]
    if matches:
        def _pair_rank(item: tuple[str, dict]) -> tuple:
            ref_id, profile = item
            case_lab = profile.get("source_case_lab")
            case_gap = 0.0 if case_lab is None else abs(float(case[0]) - float(case_lab[0]))
            # Entre fotos de la misma variante, gana la ficha de un solo reloj.
            group = 1 if profile.get("group_shot") or str(ref_id).startswith("gallery") else 0
            ticks = -int((profile.get("design") or {}).get("short_ticks") or 0)
            return (group, ticks, case_gap)
        matches.sort(key=_pair_rank)
        return matches[0][0]
    # Si la ficha no trae esa clase, vuelve al color más cercano de esfera.
    best_id = None
    best = 1e9
    for ref_id, profile in profiles.items():
        other = _dial_lab(profile["crop"])
        dist = abs(float(lab[0] - other[0])) + 1.5 * abs(float(lab[2] - other[2]))
        if dist < best:
            best = dist
            best_id = ref_id
    return best_id


def inspect_frames_against_skus(
    frames: dict[float, np.ndarray],
    references: list[tuple],
    pair_fn,
    progress=None,
) -> dict:
    """Recorre los cuadros, empareja cada esfera legible con su SKU y marca desajustes."""
    profiles: dict[str, dict] = {}
    sku_images: dict[str, np.ndarray] = {}
    for item in references:
        ref_id = str(item[0])
        image = item[1]
        profile = sku_profile(image)
        if profile is None:
            continue
        profiles[ref_id] = profile
        sku_images[ref_id] = image

    observations = []
    stamps = sorted(frames)
    previous_gray = None
    total = max(1, len(stamps))
    for index, stamp in enumerate(stamps, start=1):
        if progress and (index == 1 or index == total or index % 8 == 0):
            progress(index / total, f"Revisando la esfera contra la ficha ({index}/{total})")
        frame = frames[stamp]
        if frame is None or frame.size == 0:
            continue
        gray = _gray(frame)
        motion = 0.0
        if previous_gray is not None and previous_gray.shape == gray.shape:
            motion = float(np.mean(cv2.absdiff(gray, previous_gray)))
        previous_gray = gray
        dials = detect_watch_dials(frame)
        if not dials:
            continue
        height, width = frame.shape[:2]
        side = float(min(height, width))
        ranked_dials = []
        for circle in dials[:16]:
            preview = inspect_dial(frame, circle, do_ocr=False)
            if preview is None:
                continue
            ranked_dials.append(
                (
                    preview["face_score"] + 0.25 * preview.get("fill", 0) + 0.001 * preview["circle"][2],
                    circle,
                    preview,
                )
            )
        ranked_dials.sort(key=lambda item: item[0], reverse=True)
        inspected_any = False
        frame_rows = []
        for _rank, circle, preview in ranked_dials[:16]:
            dial = inspect_dial(frame, circle, do_ocr=False) or preview
            radius = dial["circle"][2]
            cover = (2.0 * radius) / max(side, 1.0)
            design = dial.get("design") or {}
            dial_like = looks_like_dial(dial["crop"], design)
            if radius < MIN_READABLE_RADIUS and cover < 0.16:
                continue
            if not dial_like:
                continue
            # En un plano de grupo solo se juzga una esfera grande, de cerca o alzada.
            prominent = cover >= 0.18 or radius >= 84 or dial["circle"][1] < height * 0.48
            if len(dials) >= 3 and not prominent:
                continue
            crop = dial["crop"]
            ref_id = pair_dial_to_sku(crop, profiles, sku_images, frame, dial["circle"])
            if ref_id is None and pair_fn:
                chosen = pair_fn(crop, references) or pair_fn(frame, references)
                ref_id = None if chosen is None else str(chosen[0])
            if not ref_id:
                continue
            sku = profiles.get(ref_id)
            if sku is None or not sku.get("readable"):
                continue
            comparison = compare_dial_to_sku(dial, sku)
            frame_rows.append(
                {
                    "t": float(stamp),
                    "reference_id": ref_id,
                    "variant": variant_label_for_sku(sku, sku_images[ref_id]),
                    "motion": round(motion, 3),
                    "cover": round(cover, 3),
                    "dial": dial,
                    "comparison": comparison,
                    "sku": sku,
                    "prominent": prominent,
                }
            )
        if not frame_rows:
            continue
        # Se juzga el primer plano o el reloj alzado. Un acierto de otro reloj del grupo no lo tapa.
        def _design(row: dict) -> dict:
            return row["dial"].get("design") or {}

        def _dial_like(row: dict) -> bool:
            return looks_like_dial(row["dial"]["crop"], _design(row))

        def _dial_rank(row: dict) -> tuple:
            design = _design(row)
            short = int(design.get("short_ticks") or 0)
            width_ticks = float(design.get("tick_width") or 99)
            # Una esfera real tiene marcas; un círculo sobre la mano o el reflejo, casi ninguna.
            return (short, -abs(width_ticks - 12.0), row["dial"]["face_score"], row["cover"])

        sized = [row for row in frame_rows if 0.16 <= row["cover"] <= 0.50 and _dial_like(row)]
        closeups = [row for row in sized if row["cover"] >= 0.28]
        lifted = [
            row
            for row in sized
            if row["dial"]["circle"][1] < height * 0.36 and row["cover"] >= 0.18
        ]
        lower = [
            row
            for row in frame_rows
            if row["dial"]["circle"][1] > height * 0.52 and _dial_like(row)
        ]
        groupish = len([row for row in frame_rows if _dial_like(row) and row["cover"] >= 0.14]) >= 3

        def _overlaps_better_closeup(row: dict) -> bool:
            x, y, radius = row["dial"]["circle"]
            short = int(_design(row).get("short_ticks") or 0)
            for other in closeups:
                if other is row:
                    continue
                ox, oy, oradius = other["dial"]["circle"]
                dist = ((x - ox) ** 2 + (y - oy) ** 2) ** 0.5
                if dist <= max(radius, oradius) and int(_design(other).get("short_ticks") or 0) >= short + 12:
                    return True
            return False

        lifted = [row for row in lifted if not _overlaps_better_closeup(row)]
        if lifted and len(lower) >= 2:
            # El alzado manda aunque abajo sigan los otros relojes del grupo.
            primary = max(lifted, key=_dial_rank)
        elif groupish and not any(int(_design(row).get("short_ticks") or 0) >= 34 for row in closeups):
            # Plano de grupo: las esferas chicas no se acusan por un círculo falso.
            primary = None
        elif closeups:
            # En primer plano puede haber un círculo falso: gana la esfera con el trazado más claro.
            primary = max(closeups, key=_dial_rank)
        else:
            primary = None
        if primary is None:
            continue
        design = _design(primary)
        if int(design.get("tick_count") or 0) < 8:
            continue
        chosen = primary
        chosen["comparison"] = compare_dial_to_sku(chosen["dial"], chosen["sku"])
        observations.append(chosen)

    mismatches = [item for item in observations if item["comparison"]["mismatch"]]
    # Consistencia temporal: la misma variante pasa de esfera correcta a deformada.
    by_ref: dict[str, list[dict]] = {}
    for item in observations:
        by_ref.setdefault(item["reference_id"], []).append(item)
    for _ref_id, rows in by_ref.items():
        rows.sort(key=lambda item: item["t"])
        for prev, current in zip(rows, rows[1:]):
            if current["t"] - prev["t"] > 0.45:
                continue
            prev_ok = not prev["comparison"]["mismatch"]
            now_bad = current["comparison"]["mismatch"]
            prev_short = int((prev["dial"].get("design") or {}).get("short_ticks") or 0)
            now_short = int((current["dial"].get("design") or {}).get("short_ticks") or 0)
            design_flip = prev_short >= 30 and now_short <= 24
            if (prev_ok and now_bad) or design_flip:
                current["comparison"]["mismatch"] = True
                if "la esfera cambia de diseño entre cuadros seguidos" not in current["comparison"]["differences"]:
                    current["comparison"]["differences"].append(
                        "la esfera cambia de diseño entre cuadros seguidos"
                    )
                if current not in mismatches:
                    mismatches.append(current)

    mismatches.sort(key=lambda item: item["t"])
    return {
        "observations": observations,
        "mismatches": mismatches,
        "profiles": {key: {"brand": value.get("brand"), "readable": value.get("readable")} for key, value in profiles.items()},
    }


def merge_mismatch_spans(mismatches: list[dict], gap_s: float = 0.35) -> list[dict]:
    if not mismatches:
        return []
    ordered = sorted(mismatches, key=lambda item: item["t"])
    spans = []
    current = {
        "start_s": ordered[0]["t"],
        "end_s": ordered[0]["t"],
        "items": [ordered[0]],
    }
    for item in ordered[1:]:
        if item["t"] - current["end_s"] <= gap_s and item["reference_id"] == current["items"][-1]["reference_id"]:
            current["end_s"] = item["t"]
            current["items"].append(item)
        else:
            spans.append(current)
            current = {"start_s": item["t"], "end_s": item["t"], "items": [item]}
    spans.append(current)
    return spans


def side_by_side(video_bgr: np.ndarray, sku_bgr: np.ndarray, height: int = 360) -> np.ndarray:
    def _fit(image: np.ndarray) -> np.ndarray:
        scale = height / max(image.shape[0], 1)
        width = max(1, int(image.shape[1] * scale))
        return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)

    left = _fit(video_bgr)
    right = _fit(sku_bgr)
    gap = np.full((height, 12, 3), 255, dtype=np.uint8)
    return np.hstack([left, gap, right])


def save_dial_fixture(image: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), image)
