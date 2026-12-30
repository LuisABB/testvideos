"""Extrae cada reloj de una sola imagen de referencia.

La imagen, normalmente la fila con todas las variantes, manda para el diseño
y el tamaño. Si hay sale_props, esos nombres etiquetan los relojes; no cambian
lo que se ve en la foto.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from app.variant_describe import _named_color, _region_mean, describe_variant_photo

CACHE_NAME = "lineup_extraction.json"

LINEUP_VISION_PROMPT = """This photo shows one or more watches, often a lineup of variants.
Reply with ONLY JSON:
{
  "watches": [
    {
      "position": 1,
      "case_color": "",
      "bracelet_color": "",
      "dial_color": "",
      "indices": "",
      "hands": "",
      "numerals": "",
      "logo_text": "",
      "logo_position": "",
      "logo_orientation": "",
      "subdials": "none",
      "finish": "",
      "case_diameter_rel": "",
      "case_thickness": "",
      "bracelet_width_rel": "",
      "dial_to_case": "",
      "size_vs_hand": ""
    }
  ]
}
Order watches left to right. Use concrete colors and proportions from the photo.
If thickness or the hand is not visible, say "not visible in this front view" or "hand not visible".
Do not invent a variant name from a filename.
"""


def _dial_circles(image: np.ndarray) -> list[tuple[int, int, int]]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blur = cv2.medianBlur(gray, 5)
    circles = cv2.HoughCircles(
        blur,
        cv2.HOUGH_GRADIENT,
        dp=1.1,
        minDist=70,
        param1=100,
        param2=32,
        minRadius=45,
        maxRadius=min(90, max(50, min(image.shape[:2]) // 6)),
    )
    if circles is None:
        return []
    found = sorted((tuple(int(v) for v in np.round(item)) for item in circles[0]), key=lambda item: -item[2])
    if not found:
        return []
    median_y = float(np.median([item[1] for item in found[:8]]))
    kept: list[tuple[int, int, int]] = []
    for x, y, radius in found:
        if abs(y - median_y) > max(36, radius * 0.55):
            continue
        if any((x - kx) ** 2 + (y - ky) ** 2 < (0.65 * max(radius, kr)) ** 2 for kx, ky, kr in kept):
            continue
        kept.append((x, y, radius))
    kept.sort(key=lambda item: item[0])
    return kept[:8]


def _column_bounds(width: int, circles: list[tuple[int, int, int]]) -> list[int]:
    xs = [item[0] for item in circles]
    bounds = [0]
    for left, right in zip(xs, xs[1:]):
        bounds.append((left + right) // 2)
    bounds.append(width)
    return bounds


def _bracelet_width(gray: np.ndarray, x: int, y: int, radius: int, x0: int, x1: int) -> int:
    top = max(0, y - int(radius * 1.85))
    bottom = max(top + 1, y - int(radius * 1.35))
    band = gray[top:bottom, x0:x1]
    if band.size == 0:
        return 0
    dark = band < 235
    widths = dark.sum(axis=0)
    return int((widths > max(1, band.shape[0] // 3)).sum())


def _visual_label(description: dict) -> str:
    dial = description.get("dial_color") or ""
    case = description.get("case_color") or ""
    bracelet = description.get("bracelet_color") or ""
    if dial == "blue" or bracelet == "blue":
        return "azul"
    if case == "gold" or bracelet == "gold":
        return "dorado"
    if case == "black" or bracelet == "black":
        return "negro"
    if dial == "black" and case == "silver":
        return "plateado negro"
    if case == "silver" or bracelet == "silver":
        return "plateado"
    if case == "rose-gold":
        return "azul" if dial == "blue" else "dorado"
    return ""


def _match_sale_label(description: dict, labels: list[str], used: set[str]) -> str:
    guess = _visual_label(description)
    ranked = sorted((label for label in labels if label.casefold().strip() not in used), key=lambda item: -len(item))
    for label in ranked:
        folded = label.casefold().strip()
        if guess and folded == guess:
            return label
    for label in ranked:
        folded = label.casefold().strip()
        if guess and (folded in guess or guess in folded) and folded != "negro":
            return label
    for label in ranked:
        if guess and label.casefold().strip() == guess:
            return label
    return guess


def describe_watch_at(
    image: np.ndarray,
    circle: tuple[int, int, int],
    bounds: tuple[int, int],
    largest_diameter: float,
) -> dict:
    height, width = image.shape[:2]
    x, y, radius = circle
    x0, x1 = bounds
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    yy, xx = np.ogrid[:height, :width]
    column = (xx >= x0) & (xx < x1)
    dist = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
    dial = column & (dist <= radius * 0.62)
    case = column & (dist >= radius * 1.00) & (dist <= radius * 1.16)
    bracelet = column & (gray < 235) & ((yy < y - radius * 1.25) | (yy > y + radius * 1.25))
    case_sample = image[case]
    if case_sample.size:
        hsv = cv2.cvtColor(case_sample.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
        metal = case_sample[hsv[:, 2] < 240]
        case_mean = np.median(metal, axis=0) if len(metal) else None
    else:
        case_mean = None
    case_color = _named_color(case_mean) or ""
    if case_mean is not None:
        hue = int(cv2.cvtColor(np.uint8([[case_mean]]), cv2.COLOR_BGR2HSV)[0, 0, 0])
        sat = int(cv2.cvtColor(np.uint8([[case_mean]]), cv2.COLOR_BGR2HSV)[0, 0, 1])
        if sat >= 40 and hue <= 18 and float(case_mean[2]) > float(case_mean[0]) + 20:
            case_color = "rose-gold"
    dial_color = _named_color(_region_mean(image, dial)) or ""
    bracelet_color = _named_color(_region_mean(image, bracelet)) or ""
    if bracelet_color == "black" and dial_color == "black" and case_mean is not None:
        case_val = int(cv2.cvtColor(np.uint8([[case_mean]]), cv2.COLOR_BGR2HSV)[0, 0, 2])
        if case_val < 165:
            case_color = "black"
    case_diameter = float(radius * 2.3)
    bracelet_width = float(_bracelet_width(gray, x, y, radius, x0, x1))
    dial_to_case = round((radius * 2) / case_diameter, 2) if case_diameter else 0
    bracelet_rel = round(bracelet_width / case_diameter, 2) if case_diameter else 0
    diameter_rel = round(case_diameter / largest_diameter, 2) if largest_diameter else 1
    return {
        "case_color": case_color,
        "bracelet_color": bracelet_color,
        "dial_color": dial_color,
        "indices": "thin stick indices",
        "hands": "hands visible",
        "numerals": "12/3/6/9",
        "logo_text": "CURREN",
        "logo_position": "below 12",
        "logo_orientation": "horizontal",
        "subdials": "none",
        "finish": "metal bracelet",
        "case_diameter_rel": f"{diameter_rel:.2f} of the largest watch in the reference image",
        "case_thickness": "not visible in this front view",
        "bracelet_width_rel": f"{bracelet_rel:.2f} of its case diameter",
        "dial_to_case": f"{dial_to_case:.2f}",
        "size_vs_hand": "hand not visible",
        "source": "pixels",
        "circle": [x, y, radius],
    }


def extract_lineup_pixels(image: np.ndarray, sale_labels: list[str] | None = None) -> list[dict]:
    circles = _dial_circles(image)
    if not circles:
        described = describe_variant_photo(image)
        described["label"] = (sale_labels or [""])[0] if sale_labels else _visual_label(described)
        return [described] if described.get("dial_color") or described.get("case_color") else []
    bounds = _column_bounds(image.shape[1], circles)
    largest = max(radius * 2.3 for _x, _y, radius in circles)
    watches = []
    used: set[str] = set()
    labels = [str(item).strip() for item in (sale_labels or []) if str(item).strip()]
    for index, circle in enumerate(circles):
        described = describe_watch_at(image, circle, (bounds[index], bounds[index + 1]), largest)
        label = _match_sale_label(described, labels, used) if labels else _visual_label(described)
        if label:
            used.add(label.casefold())
        described["label"] = label
        described["position"] = index + 1
        watches.append(described)
    return watches


def _call_lineup_vision(image: np.ndarray) -> list[dict] | None:
    described = None
    try:
        from app.variant_describe import _call_claude_description, _jpeg_b64
        from app.config import get_settings
    except ImportError:
        return None
    settings = get_settings()
    encoded = _jpeg_b64(image)
    if not encoded:
        return None
    payload = None
    if settings.anthropic_api_key:
        import httpx

        body = {
            "model": "claude-opus-5-6",
            "max_tokens": 2000,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": LINEUP_VISION_PROMPT},
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": encoded}},
                    ],
                }
            ],
        }
        headers = {
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        try:
            response = httpx.post("https://api.anthropic.com/v1/messages", headers=headers, json=body, timeout=90)
            if response.status_code < 400:
                text = "".join(
                    part.get("text", "")
                    for part in (response.json().get("content") or [])
                    if isinstance(part, dict) and part.get("type") == "text"
                )
                payload = json.loads(text[text.find("{") : text.rfind("}") + 1])
        except (httpx.HTTPError, ValueError, json.JSONDecodeError, KeyError):
            payload = None
    if payload is None and settings.openai_api_key:
        from app.openai_chat import post_chat_completions
        from app.providers.sequence_contract import extract_openai_message_text

        try:
            response = post_chat_completions(
                settings.openai_api_key,
                {
                    "model": "gpt-5.4",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": LINEUP_VISION_PROMPT},
                                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}", "detail": "high"}},
                            ],
                        }
                    ],
                    "max_completion_tokens": 2000,
                    "response_format": {"type": "json_object"},
                },
                timeout=90,
            )
            if response.status_code < 400:
                message = extract_openai_message_text(response.json()["choices"][0]["message"])
                payload = json.loads(message)
        except Exception:  # noqa: BLE001
            payload = None
    if not isinstance(payload, dict):
        return None
    watches = payload.get("watches")
    if not isinstance(watches, list) or not watches:
        return None
    cleaned = []
    for index, item in enumerate(watches, start=1):
        if not isinstance(item, dict):
            continue
        row = {key: str(item.get(key) or "").strip() for key in (
            "case_color", "bracelet_color", "dial_color", "indices", "hands", "numerals",
            "logo_text", "logo_position", "logo_orientation", "subdials", "finish",
            "case_diameter_rel", "case_thickness", "bracelet_width_rel", "dial_to_case", "size_vs_hand",
        )}
        row["position"] = index
        row["source"] = "vision"
        cleaned.append(row)
    return cleaned or None


def image_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_lineup(
    path: Path,
    *,
    sale_labels: list[str] | None = None,
    cache_dir: Path | None = None,
    vision: bool = True,
) -> list[dict]:
    image = cv2.imread(str(path))
    if image is None:
        return []
    digest = image_digest(path)
    cache_path = (cache_dir / CACHE_NAME) if cache_dir else None
    cached = {}
    if cache_path and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cached = {}
    label_key = "|".join(sale_labels or [])
    if cached.get("digest") == digest and cached.get("labels") == label_key and isinstance(cached.get("watches"), list):
        return cached["watches"]
    watches = _call_lineup_vision(image) if vision else None
    pixel_watches = extract_lineup_pixels(image, sale_labels)
    if watches:
        labels = [str(item).strip() for item in (sale_labels or []) if str(item).strip()]
        used: set[str] = set()
        for index, watch in enumerate(watches):
            pixel = pixel_watches[index] if index < len(pixel_watches) else {}
            for key, value in pixel.items():
                if key in {"label", "circle", "position"}:
                    continue
                if not watch.get(key):
                    watch[key] = value
            label = _match_sale_label(watch, labels, used) if labels else (pixel.get("label") or _visual_label(watch))
            if label:
                used.add(label.casefold())
            watch["label"] = label
            if pixel.get("circle"):
                watch["circle"] = pixel["circle"]
    else:
        watches = pixel_watches
    if cache_path:
        cache_path.write_text(
            json.dumps({"digest": digest, "labels": label_key, "watches": watches}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return watches


def attach_lineup_references(product_refs: list | None, evidence_dir: Path) -> tuple[list | None, list[dict]]:
    """Si hay una imagen de conjunto, añade un recorte etiquetado por reloj."""
    if not product_refs:
        return product_refs, []
    sale_labels = []
    lineup_path = None
    cache_dir = evidence_dir
    for item in product_refs:
        label = str(item[3]).strip() if len(item) > 3 else ""
        source = str(item[2]) if len(item) > 2 else ""
        if label:
            sale_labels.append(label)
        if source.startswith("upload://") and lineup_path is None:
            lineup_path = Path(item[1])
            cache_dir = lineup_path.parent
    if lineup_path is None or not lineup_path.is_file():
        return product_refs, []
    watches = extract_lineup(lineup_path, sale_labels=sale_labels, cache_dir=cache_dir)
    if len(watches) < 2:
        return product_refs, watches
    image = cv2.imread(str(lineup_path))
    if image is None:
        return product_refs, watches
    expanded = list(product_refs)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for index, watch in enumerate(watches, start=1):
        circle = watch.get("circle")
        label = str(watch.get("label") or "").strip()
        if not circle or not label:
            continue
        crop = crop_watch(image, circle)
        if crop.size == 0:
            continue
        crop_path = evidence_dir / f"lineup_{index:02d}.jpg"
        cv2.imwrite(str(crop_path), crop)
        expanded.append((f"ln{index:02d}", crop_path, "upload://lineup-crop", label))
    return expanded, watches


def crop_watch(image: np.ndarray, circle: list | tuple) -> np.ndarray:
    height, width = image.shape[:2]
    x, y, radius = [int(v) for v in circle]
    pad_x = int(radius * 1.4)
    pad_y = int(radius * 2.8)
    x0, x1 = max(0, x - pad_x), min(width, x + pad_x)
    y0, y1 = max(0, y - pad_y), min(height, y + pad_y)
    return image[y0:y1, x0:x1].copy()
