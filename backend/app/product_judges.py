"""Doble juez de la ficha: Claude primero, GPT de segunda opinión.

Un cuadro queda marcado si cualquiera de los dos jueces lo marca.
La revisión local de la esfera se combina después, también con O.
"""

from __future__ import annotations

import base64
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import cv2
import httpx
import numpy as np

from app.config import get_settings
from app.openai_chat import post_chat_completions
from app.providers.sequence_contract import extract_openai_message_text, parse_json_object

DEFAULT_JUDGE_PRIMARY = "claude-opus-5-6"
DEFAULT_JUDGE_SECONDARY = "gpt-5.4"
CLAUDE_JUDGE_MAX_TOKENS = 8000
OPENAI_JUDGE_MAX_TOKENS = 4000

JUDGE_PROMPT = """Comparas fotos de la ficha de un producto con cuadros de un video de venta.
Cada cuadro va con la foto de la misma variante. Responde SOLO un JSON válido, sin markdown:
{
  "match": true o false,
  "severity": "none" | "revisar" | "alto",
  "pairings": [
    {
      "timestamp_s": número,
      "reference_id": "id de la foto de esa variante",
      "variant": "nombre corto, color de caja y de esfera",
      "group_shot": true o false
    }
  ],
  "mismatches": [
    {
      "timestamp_s": número,
      "variant": "variante vista",
      "differences": ["detalle concreto"],
      "reason_es": "frase en español con la variante, el segundo y qué difiere",
      "logo_letters": "letras leídas en el logotipo, o vacío si no se lee"
    }
  ],
  "notes": "observación breve en español"
}

Revisa letra por letra, contra la foto de ESA variante:
- Legibilidad del logotipo. Si la ficha dice CURREN, el video tiene que leer CURREN, no CUKREN ni letras deformadas.
- Orientación del logotipo respecto de la esfera, alineado con el eje 12-6.
- Forma de los números o índices, su sitio y su cantidad.
- Agujas y bisel.
- Si entre dos cuadros cambia el diseño de la misma esfera, es un desajuste.

No inventes un defecto por el ángulo, un reflejo o un recorte. Si no se ve con claridad, match=true y explícalo.
Si el logotipo está deformado, mal escrito o girado, o si faltan números que la ficha sí muestra, match=false y severity=alto.
"""


def judge_primary_model() -> str:
    dedicated = os.environ.get("MARCO_PRODUCT_JUDGE_PRIMARY", "").strip()
    if dedicated:
        return dedicated
    settings = get_settings()
    configured = (getattr(settings, "product_judge_primary", "") or "").strip()
    return configured or DEFAULT_JUDGE_PRIMARY


def judge_secondary_model() -> str:
    dedicated = os.environ.get("MARCO_PRODUCT_JUDGE_SECONDARY", "").strip()
    if dedicated:
        return dedicated
    legacy = os.environ.get("MARCO_PRODUCT_VISION_MODEL", "").strip()
    if legacy:
        return legacy
    settings = get_settings()
    configured = (getattr(settings, "product_judge_secondary", "") or "").strip()
    return configured or DEFAULT_JUDGE_SECONDARY


def _jpeg_b64(frame: np.ndarray, quality: int = 86) -> str:
    ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def parse_judge_json(text: str) -> dict:
    payload = parse_json_object(text)
    if not isinstance(payload, dict) or payload.get("parse_error"):
        raise ValueError("El juez no devolvió un JSON usable.")
    return payload


def _openai_content(prompt: str, items: list[dict]) -> list[dict]:
    content: list[dict] = [{"type": "text", "text": prompt}]
    for item in items:
        content.append({"type": "text", "text": item["label"]})
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{item['b64']}", "detail": "high"},
            }
        )
    return content


def _claude_content(prompt: str, items: list[dict]) -> list[dict]:
    content: list[dict] = [{"type": "text", "text": prompt}]
    for item in items:
        content.append({"type": "text", "text": item["label"]})
        content.append(
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": item["b64"]},
            }
        )
    return content


def build_judge_items(
    references: list[tuple],
    frames: list[tuple[float, np.ndarray]],
    pair_fn,
) -> list[dict]:
    """Cada cuadro va con la foto de la misma variante."""
    items: list[dict] = []
    sent_refs: set[str] = set()
    for item in references:
        ref_id, image = str(item[0]), item[1]
        encoded = _jpeg_b64(image)
        if not encoded or ref_id in sent_refs:
            continue
        sent_refs.add(ref_id)
        items.append({"label": f"Foto de la ficha ({ref_id}). Variante listada.", "b64": encoded})
    for stamp, frame in frames:
        encoded = _jpeg_b64(frame)
        if not encoded:
            continue
        chosen = pair_fn(frame, references) if pair_fn and references else None
        ref_id = str(chosen[0]) if chosen is not None else ""
        label = f"Cuadro del video en t={stamp:.2f}s."
        if ref_id:
            label += f" Compáralo con la foto de la misma variante ({ref_id})."
        items.append({"label": label, "b64": encoded})
        if chosen is not None:
            ref_encoded = _jpeg_b64(chosen[1])
            if ref_encoded:
                items.append(
                    {
                        "label": f"Referencia de la misma variante para t={stamp:.2f}s ({ref_id}).",
                        "b64": ref_encoded,
                    }
                )
    return items


def call_claude_judge(items: list[dict], model: str | None = None) -> dict:
    settings = get_settings()
    model = model or judge_primary_model()
    if not settings.anthropic_api_key:
        return {
            "status": "unavailable",
            "provider": "claude",
            "model": model,
            "detail": (
                f"Falta ANTHROPIC_API_KEY. El juez principal ({model}) no se ejecutó. "
                "Sigue el segundo juez y la revisión local de la esfera."
            ),
            "payload": None,
        }
    body = {
        "model": model,
        "max_tokens": CLAUDE_JUDGE_MAX_TOKENS,
        "messages": [{"role": "user", "content": _claude_content(JUDGE_PROMPT, items)}],
    }
    headers = {
        "x-api-key": settings.anthropic_api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    try:
        response = httpx.post("https://api.anthropic.com/v1/messages", headers=headers, json=body, timeout=180)
        if response.status_code >= 400 and "temperature" in (response.text or "").lower():
            body.pop("temperature", None)
            response = httpx.post("https://api.anthropic.com/v1/messages", headers=headers, json=body, timeout=180)
    except httpx.HTTPError:
        return {
            "status": "error",
            "provider": "claude",
            "model": model,
            "detail": f"No se pudo contactar al juez principal ({model}). Sigue el otro juez.",
            "payload": None,
        }
    if response.status_code >= 400:
        return {
            "status": "error",
            "provider": "claude",
            "model": model,
            "detail": f"El juez principal respondió HTTP {response.status_code}. Sigue el otro juez.",
            "payload": None,
        }
    parts = (response.json().get("content") or [])
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict) and part.get("type") == "text")
    try:
        payload = parse_judge_json(text)
    except (ValueError, TypeError):
        return {
            "status": "error",
            "provider": "claude",
            "model": model,
            "detail": f"El juez principal ({model}) no devolvió un JSON usable. Sigue el otro juez.",
            "payload": None,
            "raw_text": text[:2000],
        }
    return {
        "status": "ok",
        "provider": "claude",
        "model": model,
        "detail": f"Juez principal {model}.",
        "payload": payload,
    }


def call_openai_judge(items: list[dict], model: str | None = None) -> dict:
    settings = get_settings()
    model = model or judge_secondary_model()
    if not settings.openai_api_key:
        return {
            "status": "unavailable",
            "provider": "openai",
            "model": model,
            "detail": (
                f"Falta OPENAI_API_KEY. El segundo juez ({model}) no se ejecutó. "
                "Sigue el juez principal y la revisión local de la esfera."
            ),
            "payload": None,
        }
    try:
        response = post_chat_completions(
            settings.openai_api_key,
            {
                "model": model,
                "messages": [{"role": "user", "content": _openai_content(JUDGE_PROMPT, items)}],
                "max_completion_tokens": OPENAI_JUDGE_MAX_TOKENS,
                "response_format": {"type": "json_object"},
            },
            timeout=180,
        )
    except httpx.HTTPError:
        return {
            "status": "error",
            "provider": "openai",
            "model": model,
            "detail": f"No se pudo contactar al segundo juez ({model}). Sigue el otro juez.",
            "payload": None,
        }
    if response.status_code >= 400:
        return {
            "status": "error",
            "provider": "openai",
            "model": model,
            "detail": f"El segundo juez respondió HTTP {response.status_code}. Sigue el otro juez.",
            "payload": None,
        }
    try:
        message = extract_openai_message_text(response.json()["choices"][0]["message"])
        payload = parse_judge_json(message)
    except (KeyError, IndexError, TypeError, ValueError):
        return {
            "status": "error",
            "provider": "openai",
            "model": model,
            "detail": f"El segundo juez ({model}) no devolvió un JSON usable. Sigue el otro juez.",
            "payload": None,
        }
    return {
        "status": "ok",
        "provider": "openai",
        "model": model,
        "detail": f"Segundo juez {model}.",
        "payload": payload,
    }


def _mismatch_key(item: dict) -> tuple:
    stamp = round(float(item.get("timestamp_s") or 0), 1)
    reason = str(item.get("reason_es") or "")
    return (stamp, reason)


def combine_judge_payloads(primary: dict, secondary: dict) -> dict | None:
    """O lógico: un desajuste de cualquiera de los dos entra al resultado."""
    payloads = []
    if primary.get("status") == "ok" and primary.get("payload"):
        payloads.append(("primary", primary))
    if secondary.get("status") == "ok" and secondary.get("payload"):
        payloads.append(("secondary", secondary))
    if not payloads:
        return None
    mismatches = []
    seen = set()
    pairings = []
    notes = []
    for role, result in payloads:
        payload = result["payload"]
        if payload.get("notes"):
            notes.append(f"{result.get('model')}: {payload['notes']}")
        for pairing in payload.get("pairings") or []:
            pairings.append(pairing)
        flagged = list(payload.get("mismatches") or [])
        if payload.get("match") is False and not flagged:
            flagged = [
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
        for item in flagged:
            row = dict(item)
            row["judge"] = role
            row["judge_model"] = result.get("model")
            key = _mismatch_key(row)
            if key in seen:
                continue
            seen.add(key)
            mismatches.append(row)
    return {
        "match": not mismatches,
        "severity": "alto" if mismatches else "none",
        "pairings": pairings,
        "mismatches": mismatches,
        "notes": " ".join(notes),
    }


def run_dual_judges(
    references: list[tuple],
    frames: list[tuple[float, np.ndarray]],
    pair_fn=None,
    primary_fn=None,
    secondary_fn=None,
    progress=None,
) -> dict:
    items = build_judge_items(references, frames, pair_fn)
    if not items:
        return {
            "status": "error",
            "detail": "No se pudieron preparar las fotos para comparar.",
            "payload": None,
            "judges": {},
        }
    primary_call = primary_fn or call_claude_judge
    secondary_call = secondary_fn or call_openai_judge
    if progress:
        progress(0.0, "Revisando la esfera con Claude Opus y GPT (0/2)")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            pool.submit(primary_call, items): "primary",
            pool.submit(secondary_call, items): "secondary",
        }
        results = {}
        done = 0
        for future in as_completed(futures):
            role = futures[future]
            results[role] = future.result()
            done += 1
            model = (results[role] or {}).get("model") or ("Claude Opus" if role == "primary" else "GPT")
            pretty = "Claude Opus" if "claude" in str(model).lower() or "opus" in str(model).lower() else str(model)
            if role == "secondary" and pretty == str(model):
                pretty = "GPT" if "gpt" in str(model).lower() else pretty
            if progress:
                progress(done / 2, f"Revisando la esfera con {pretty} ({done}/2)")
        primary = results["primary"]
        secondary = results["secondary"]
    notices = []
    for result in (primary, secondary):
        if result.get("status") != "ok" and result.get("detail"):
            notices.append(result["detail"])
    payload = combine_judge_payloads(primary, secondary)
    judges = {
        "primary": {
            "status": primary.get("status"),
            "model": primary.get("model"),
            "detail": primary.get("detail"),
            "mismatches": (primary.get("payload") or {}).get("mismatches") or [],
        },
        "secondary": {
            "status": secondary.get("status"),
            "model": secondary.get("model"),
            "detail": secondary.get("detail"),
            "mismatches": (secondary.get("payload") or {}).get("mismatches") or [],
        },
    }
    if payload is None:
        detail = " ".join(notices) or "Ningún juez devolvió una comparación. No se inventa un desajuste."
        status = "unavailable" if all(item.get("status") == "unavailable" for item in (primary, secondary)) else "error"
        return {"status": status, "detail": detail, "payload": None, "judges": judges}
    detail = (
        f"Doble juez: {primary.get('model')} y {secondary.get('model')}. "
        "Un cuadro se marca si cualquiera de los dos, o la revisión local de la esfera, ve un desajuste."
    )
    if notices:
        detail = detail + " " + " ".join(notices)
    return {
        "status": "ok",
        "detail": detail,
        "payload": payload,
        "judges": judges,
        "model": primary.get("model"),
    }


def _near(stamp: float, other: float, window: float = 0.15) -> bool:
    return abs(float(stamp) - float(other)) <= window


def annotate_pair_judges(pairs: list[dict], local_findings: list[dict], judges: dict | None) -> list[dict]:
    """En cada cuadro: qué juez lo marcó, su razón y si coincidieron."""
    judges = judges or {}
    primary = judges.get("primary") or {
        "status": "unavailable",
        "model": judge_primary_model(),
        "detail": f"Falta ANTHROPIC_API_KEY. El juez principal ({judge_primary_model()}) no se ejecutó.",
        "mismatches": [],
    }
    secondary = judges.get("secondary") or {
        "status": "unavailable",
        "model": judge_secondary_model(),
        "detail": f"Falta OPENAI_API_KEY. El segundo juez ({judge_secondary_model()}) no se ejecutó.",
        "mismatches": [],
    }
    annotated = []
    for pair in pairs:
        stamp = float(pair.get("t") or 0)
        rows = []
        local_hit = next(
            (
                item
                for item in local_findings
                if float(item.get("start_s") or 0) - 0.15 <= stamp <= float(item.get("end_s") or item.get("start_s") or 0) + 0.15
                or _near(stamp, float((item.get("_pair") or {}).get("t") or -99))
            ),
            None,
        )
        rows.append(
            {
                "id": "deterministic",
                "label": "Revisión local de la esfera",
                "ran": True,
                "flagged": bool(local_hit) or bool(pair.get("mismatch")),
                "reason": (local_hit or {}).get("reason") or "",
            }
        )
        for key, label in (("primary", "Juez principal"), ("secondary", "Segundo juez")):
            block = primary if key == "primary" else secondary
            ran = block.get("status") == "ok"
            hit = None
            if ran:
                hit = next(
                    (item for item in block.get("mismatches") or [] if _near(stamp, float(item.get("timestamp_s") or 0))),
                    None,
                )
            rows.append(
                {
                    "id": key,
                    "label": f"{label} ({block.get('model') or 'sin modelo'})",
                    "ran": ran,
                    "flagged": bool(hit),
                    "reason": str((hit or {}).get("reason_es") or ""),
                    "detail": block.get("detail") or "",
                }
            )
        ran_flags = [row["flagged"] for row in rows if row["ran"]]
        agreed = len(set(ran_flags)) <= 1
        flagged = any(row["flagged"] for row in rows if row["ran"])
        updated = dict(pair)
        updated["judges"] = rows
        updated["judges_agreed"] = agreed
        if flagged:
            updated["mismatch"] = True
        annotated.append(updated)
    return annotated
