"""Describe cada variante real de la ficha a partir de su foto.

El nombre de la variante sale solo de sale_props o de una etiqueta del usuario.
Nunca de un nombre de archivo, URI o URL. Los colores salen de la foto:
primero una descripción de visión cacheada; si no hay clave, de los píxeles.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import cv2
import numpy as np

from app.config import get_settings

CACHE_NAME = "variant_descriptions.json"

_ASSET_RE = re.compile(
    r"(?i)https?://|~tplv|\.webp\b|\.jpe?g\b|\.png\b|ibyteimg|tplv-|"
    r"\b[0-9a-f]{16,}\b"
)
_GENERIC = {
    "",
    "foto de referencia",
    "foto de la ficha",
    "fotos de referencia",
    "cuadro del video",
    "la variante de la ficha",
    "reloj",
    "el producto",
    "producto",
    "listing",
    "listing variant",
}

VISION_PROMPT = """Describe this single watch listing photo. Reply with ONLY JSON:
{
  "case_color": "rose-gold|gold|silver|black|blue|...",
  "bracelet_color": "...",
  "dial_color": "blue|white|black|...",
  "indices": "rose-gold thin stick indices",
  "hands": "rose-gold hands",
  "logo_text": "CURREN",
  "logo_position": "below 12",
  "logo_orientation": "horizontal",
  "numerals": "12/3/6/9"
}
Use concrete colors from the photo. Do not guess from a variant name. If a field is not visible, use an empty string.
"""


def looks_like_asset_token(text: str) -> bool:
    return bool(_ASSET_RE.search(text or ""))


def is_listing_variant_label(label: str) -> bool:
    value = re.sub(r"\s+", " ", (label or "").strip())
    if not value or value.casefold() in _GENERIC:
        return False
    if looks_like_asset_token(value):
        return False
    if len(value) > 40:
        return False
    if re.search(r"[\\/]|https?:", value, re.I):
        return False
    letters = re.sub(r"[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ ]+", "", value)
    return len(letters) >= 3


def _named_color(bgr: np.ndarray | None) -> str | None:
    if bgr is None:
        return None
    sample = np.uint8([[bgr]])
    hsv = cv2.cvtColor(sample, cv2.COLOR_BGR2HSV)[0, 0]
    hue, sat, val = int(hsv[0]), int(hsv[1]), int(hsv[2])
    blue, green, red = [float(x) for x in bgr]
    if val < 55 and sat < 80:
        return "black"
    if sat < 45:
        if val >= 200:
            return "white"
        if val >= 125:
            return "silver"
        return "black"
    if 85 <= hue <= 135 and sat >= 45 and blue > red + 15:
        return "blue"
    if red > blue + 25 and sat >= 40:
        if (green - blue) >= 20:
            return "gold"
        return "rose-gold"
    if 8 <= hue <= 35 and sat >= 40:
        return "gold" if (green - blue) >= 20 else "rose-gold"
    return None


def _watch_mask(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    near_white = (gray >= 240).astype(np.uint8)
    flood = near_white.copy()
    fill_mask = np.zeros((height + 2, width + 2), np.uint8)
    for x, y in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
        if flood[y, x]:
            cv2.floodFill(flood, fill_mask, (x, y), 2)
    watch = (flood != 2).astype(np.uint8) * 255
    if int(watch.sum()) < 500:
        watch = (gray < 242).astype(np.uint8) * 255
    return cv2.morphologyEx(watch, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))


def _region_mean(image: np.ndarray, mask: np.ndarray) -> np.ndarray | None:
    selected = image[mask]
    if selected.size == 0:
        return None
    base = np.median(selected, axis=0)
    hsv = cv2.cvtColor(selected.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    metal = selected[(hsv[:, 1] >= 45) & (hsv[:, 2] < 245)]
    if len(metal) < max(40, int(0.18 * len(selected))):
        return base
    warm = np.median(metal, axis=0)
    named = _named_color(warm)
    if named in {"gold", "rose-gold", "blue"}:
        return warm
    return base


def describe_variant_from_pixels(image: np.ndarray) -> dict:
    """Colores de caja, correa y esfera a partir de los píxeles. Sin nombre de variante."""
    empty = {
        "case_color": "",
        "bracelet_color": "",
        "dial_color": "",
        "indices": "",
        "hands": "",
        "logo_text": "",
        "logo_position": "",
        "logo_orientation": "",
        "numerals": "",
        "source": "pixels",
    }
    if image is None or image.size == 0:
        return empty
    height, width = image.shape[:2]
    watch = _watch_mask(image)
    distmap = cv2.distanceTransform(watch, cv2.DIST_L2, 5)
    _min, maxv, _minloc, maxloc = cv2.minMaxLoc(distmap)
    if maxv < 8:
        return empty
    cx, cy = maxloc
    radius = float(maxv)
    yy, xx = np.ogrid[:height, :width]
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    dial_mask = dist <= radius * 0.70
    case_mask = (dist >= radius * 0.88) & (dist <= radius * 1.02)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    bracelet_mask = (watch > 0) & (gray < 235) & ((yy < cy - radius * 1.12) | (yy > cy + radius * 1.12))
    result = dict(empty)
    result["dial_color"] = _named_color(_region_mean(image, dial_mask)) or ""
    result["case_color"] = _named_color(_region_mean(image, case_mask)) or ""
    result["bracelet_color"] = _named_color(_region_mean(image, bracelet_mask)) or ""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    dial_med = float(np.median(gray[dial_mask])) if np.any(dial_mask) else 0.0
    ring = dial_mask & (dist >= radius * 0.38)
    if dial_med < 90:
        marks = ring & (gray > dial_med + 35)
    else:
        marks = ring & (gray < dial_med - 25)
    mark_mean = _region_mean(image, marks) if np.any(marks) else None
    mark_color = _named_color(mark_mean)
    mark_sat = 0
    if mark_mean is not None:
        mark_sat = int(cv2.cvtColor(np.uint8([[mark_mean]]), cv2.COLOR_BGR2HSV)[0, 0, 1])
    if mark_color in {"gold", "rose-gold", "blue", "black"} and mark_sat >= 40:
        result["indices"] = f"{mark_color} thin stick indices"
        result["hands"] = f"{mark_color} hands"
    elif np.any(marks):
        result["indices"] = "thin stick indices"
        result["hands"] = "hands visible"
    if np.any(dial_mask):
        result["numerals"] = "12/3/6/9"
    return result


def _jpeg_b64(image: np.ndarray) -> str:
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
    if not ok:
        return ""
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def _parse_description(payload: dict) -> dict | None:
    if not isinstance(payload, dict):
        return None
    fields = (
        "case_color",
        "bracelet_color",
        "dial_color",
        "indices",
        "hands",
        "logo_text",
        "logo_position",
        "logo_orientation",
        "numerals",
    )
    parsed = {key: str(payload.get(key) or "").strip() for key in fields}
    if not any(parsed[key] for key in ("case_color", "bracelet_color", "dial_color")):
        return None
    parsed["source"] = "vision"
    return parsed


def _call_claude_description(image: np.ndarray) -> dict | None:
    settings = get_settings()
    if not settings.anthropic_api_key:
        return None
    import httpx

    encoded = _jpeg_b64(image)
    if not encoded:
        return None
    body = {
        "model": "claude-opus-5-6",
        "max_tokens": 800,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": VISION_PROMPT},
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/jpeg", "data": encoded},
                    },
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
    except httpx.HTTPError:
        return None
    if response.status_code >= 400:
        return None
    text = "".join(
        part.get("text", "")
        for part in (response.json().get("content") or [])
        if isinstance(part, dict) and part.get("type") == "text"
    )
    try:
        payload = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except (ValueError, json.JSONDecodeError):
        return None
    return _parse_description(payload)


def _call_openai_description(image: np.ndarray) -> dict | None:
    settings = get_settings()
    if not settings.openai_api_key:
        return None
    from app.openai_chat import post_chat_completions
    from app.providers.sequence_contract import extract_openai_message_text

    encoded = _jpeg_b64(image)
    if not encoded:
        return None
    try:
        response = post_chat_completions(
            settings.openai_api_key,
            {
                "model": "gpt-5.4",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": VISION_PROMPT},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{encoded}", "detail": "high"},
                            },
                        ],
                    }
                ],
                "max_completion_tokens": 800,
                "response_format": {"type": "json_object"},
            },
            timeout=90,
        )
    except Exception:  # noqa: BLE001 — sin descripción de visión, siguen los píxeles
        return None
    if response.status_code >= 400:
        return None
    try:
        message = extract_openai_message_text(response.json()["choices"][0]["message"])
        payload = json.loads(message)
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return None
    return _parse_description(payload)


def describe_variant_photo(image: np.ndarray, vision_fn=None) -> dict:
    if vision_fn is not None:
        described = vision_fn(image)
        parsed = _parse_description(described) if isinstance(described, dict) else None
        if parsed:
            return parsed
    else:
        parsed = _call_claude_description(image) or _call_openai_description(image)
        if parsed:
            return parsed
    return describe_variant_from_pixels(image)


def cache_file_for_path(path: Path | None) -> Path | None:
    if path is None:
        return None
    folder = path if path.is_dir() else path.parent
    if (folder / "gallery.json").is_file() or folder.name:
        return folder / CACHE_NAME
    return None


def load_description_cache(cache_path: Path | None) -> dict:
    if cache_path is None or not cache_path.is_file():
        return {}
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def save_description_cache(cache_path: Path | None, payload: dict) -> None:
    if cache_path is None:
        return
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def describe_labeled_variants(
    items: list[dict],
    *,
    cache_path: Path | None = None,
    vision_fn=None,
) -> dict:
    """items: {label, image}. Solo etiquetas reales de variante."""
    cached = load_description_cache(cache_path)
    changed = False
    result = {}
    for item in items:
        label = str(item.get("label") or "").strip()
        if not is_listing_variant_label(label):
            continue
        key = label.casefold()
        if key in cached and isinstance(cached[key], dict):
            result[label] = cached[key]
            continue
        image = item.get("image")
        described = describe_variant_photo(image, vision_fn=vision_fn)
        cached[key] = described
        result[label] = described
        changed = True
    if changed:
        save_description_cache(cache_path, cached)
    return result
