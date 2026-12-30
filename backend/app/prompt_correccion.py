"""Análisis del informe y prompt corregido. Usa el modelo de visión si hay clave; si no, la plantilla."""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import cv2

from app.config import get_settings
from app.prompt_mejora import (
    build_improvement_prompt,
    contains_edit_language,
    contains_asset_reference,
    contains_placeholder_design,
    mostly_spanish,
    repair_generation_prompt,
    shots_use_variant_variables,
    variants_block_first,
)

MAX_PROMPT_CHARS = 4000
TARGET_PROMPT_CHARS = 3000
MAX_ORIGINAL_PROMPT_CHARS = 8000
MAX_SKU_IMAGES = 12
MAX_EVIDENCE_IMAGES = 8
DEFAULT_PROMPT_MODEL = "gpt-5.4"
MAX_ATTEMPTS = 3

NOTICE_NO_KEY = (
    "No hay OPENAI_API_KEY en el servidor. Se muestra el prompt de plantilla "
    "armado con el informe. No se analizó el prompt de entrada con un modelo."
)
NOTICE_CALL_FAILED = (
    "El modelo no pudo redactar el prompt corregido. Se muestra el prompt de "
    "plantilla armado con el informe."
)
NOTICE_NO_ORIGINAL = (
    "No pegaste el prompt con el que se generó el video. El prompt corregido "
    "se armó a partir del informe y de las fotos de la ficha."
)

_ASPECT_RE = re.compile(
    r"(?i)(?:formato\s+)?(?:vertical\s+)?9\s*[:x×]\s*16|"
    r"aspect(?:o)?(?:\s*ratio)?\s*(?:de\s*)?9\s*[:x×]\s*16"
)
_AT_TAG_RE = re.compile(r"@[A-Za-z0-9_\-]+")
_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)

SYSTEM_PROMPT = """You write product-video prompts for TikTok Shop Mexico.
Reply with ONLY a JSON object. Keys:
- analisis: short diagnosis in Mexican Spanish (es-MX). Relate each report finding to its likely cause in the original prompt.
- prompt_corregido: complete generation prompt in ENGLISH, written from scratch, ready to paste into Dreamina or Seedance. Those tools do not edit an existing video. Do not write edit instructions. The original user prompt may be in Spanish; still write prompt_corregido in English.
- cambios: short Spanish (es-MX) sentences comparing the original prompt with the corrected one. Empty list if there is no original prompt.
- sin_prompt_original: true if the original prompt was not provided.

Hard rules for prompt_corregido:
- English only. Maximum 4000 characters. Aim for 3000 or fewer.
- Do not write "vertical 9:16", "9:16", "9x16" or any mention of that aspect ratio.
- Do not use @ tags (no @imagen, @ref, @sku).
- Start exactly with the Variants: block. That block is the prompt's VARIABLES. List ONLY real listing variants (TikTok sale_props values or user-labeled variants), never gallery photos, filenames, URLs, image ids or hashes. Translate variant names into English (for example "Silver with black dial") and keep the original listing name in parentheses.
- For each variant give the same complete fields from the photo: case color, bracelet color, dial color, indices, hands, numerals, logo text/position/orientation, exact brand spelling. Never guess colors from the variant name. Never write placeholders such as "color of that variant".
- After Variants: Scene, Shot sequence with timestamps for the full video, Requirements and Style.
- Everywhere outside the Variants block, refer to watches ONLY by those variables, using the variant number and English name, for example "Variant 2 (Silver with black dial)". Never use links, filenames, image ids or raw descriptions. Each shot must say which variant or variants are on screen.
- Do not write http, ~tplv, .webp or hex-hash tokens anywhere in the prompt.
- If the original prompt is available, follow its creative intent (for example a group shot of all watches, then a hand lifts one). If it is not, use the report timeline: group shot first, then a close-up of each variant shown.
- Describe every shot in order, with the target duration. Do not say which stretch to keep or cut.
- In the prompt only state the correct listing design. Video defects belong in analisis.
- Ask for real hand motion in a continuous shot. The product must look identical to the listing in every frame. No morphing. No static end card.
- Do not invent specifications (measurements, materials, water resistance, price).
If there is no original prompt, still generate a complete English prompt from the report and the photos, and say so in analisis.
"""


def prompt_model() -> str:
    """MARCO_PROMPT_MODEL, o gpt-5.4. No hereda OPENAI_VISION_MODEL."""
    dedicated = os.environ.get("MARCO_PROMPT_MODEL", "").strip()
    if dedicated:
        return dedicated
    settings = get_settings()
    configured = (getattr(settings, "prompt_model", "") or "").strip()
    return configured or DEFAULT_PROMPT_MODEL


def clip_original_prompt(text: str | None) -> str:
    value = (text or "").strip()
    if len(value) > MAX_ORIGINAL_PROMPT_CHARS:
        return value[:MAX_ORIGINAL_PROMPT_CHARS].rstrip()
    return value


def contains_forbidden_aspect(text: str) -> bool:
    return bool(_ASPECT_RE.search(text or ""))


def contains_at_tag(text: str) -> bool:
    return bool(_AT_TAG_RE.search(text or ""))


def sanitize_generated_text(text: str) -> str:
    """Quita la relación de aspecto prohibida y las etiquetas con @."""
    cleaned = _ASPECT_RE.sub(" ", text or "")
    cleaned = _AT_TAG_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned)
    return cleaned.strip()


def trim_to_limit(text: str, limit: int = MAX_PROMPT_CHARS) -> str:
    value = (text or "").strip()
    if len(value) <= limit:
        return value
    cut = value[:limit]
    for separator in ("\n\n", "\n", ". ", " "):
        index = cut.rfind(separator)
        if index >= int(limit * 0.6):
            cut = cut[: index + (1 if separator == ". " else 0)]
            break
    return cut.rstrip()


def enforce_prompt_rules(text: str) -> str:
    cleaned = sanitize_generated_text(text)
    cleaned = trim_to_limit(cleaned, MAX_PROMPT_CHARS)
    if contains_forbidden_aspect(cleaned) or contains_at_tag(cleaned):
        cleaned = sanitize_generated_text(cleaned)
        cleaned = trim_to_limit(cleaned, MAX_PROMPT_CHARS)
    return cleaned


def _parse_model_json(text: str) -> dict:
    blob = (text or "").strip()
    blob = _JSON_FENCE_RE.sub("", blob).strip()
    try:
        payload = json.loads(blob)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", blob, re.S)
        if not match:
            raise
        payload = json.loads(match.group(0))
    if not isinstance(payload, dict):
        raise ValueError("La respuesta del modelo no es un objeto.")
    return payload


def _jpeg_b64(path: Path, max_side: int = 768) -> str:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        payload = path.read_bytes()
        if not payload:
            return ""
        encoded = base64.b64encode(payload).decode("ascii")
        return encoded
    height, width = image.shape[:2]
    side = max(height, width)
    if side > max_side:
        scale = max_side / float(side)
        image = cv2.resize(
            image,
            (max(1, int(width * scale)), max(1, int(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
    if not ok:
        return ""
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def _image_part(encoded: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}", "detail": "high"}}


def _safe_evidence_name(url: str) -> str | None:
    name = (url or "").rsplit("/", 1)[-1]
    if not name or "/" in name or ".." in name:
        return None
    return name


def collect_prompt_images(
    report: dict,
    evidence_dir: Path | None,
    product_refs: list | None = None,
) -> list[dict]:
    """Fotos del SKU y cuadros de desajuste, con una etiqueta para el modelo."""
    images: list[dict] = []
    seen: set[str] = set()

    def add(path: Path | None, label: str) -> None:
        if path is None or not path.is_file():
            return
        key = str(path.resolve())
        if key in seen:
            return
        encoded = _jpeg_b64(path)
        if not encoded:
            return
        seen.add(key)
        images.append({"label": label, "path": str(path), "b64": encoded})

    sku_count = 0
    for item in product_refs or []:
        if sku_count >= MAX_SKU_IMAGES:
            break
        ref_id = str(item[0]) if item else ""
        path = Path(item[1]) if len(item) > 1 else None
        source = str(item[2]) if len(item) > 2 else ""
        label = f"Foto de la ficha ({ref_id})"
        if source:
            label += f". Origen: {source}"
        add(path, label)
        sku_count += 1

    if evidence_dir and evidence_dir.is_dir() and sku_count < MAX_SKU_IMAGES:
        for path in sorted(evidence_dir.glob("ref_*.jpg")):
            if sku_count >= MAX_SKU_IMAGES:
                break
            add(path, f"Foto de la ficha guardada ({path.stem})")
            sku_count += 1

    product = ((report.get("modules") or {}).get("product") or {})
    comparison = product.get("comparison") or {}
    for ref in comparison.get("references") or []:
        if sku_count >= MAX_SKU_IMAGES:
            break
        name = _safe_evidence_name(str(ref.get("url") or ""))
        path = (evidence_dir / name) if evidence_dir and name else None
        label = f"Foto de referencia {ref.get('id') or ''} {ref.get('label') or ''}".strip()
        add(path, label)
        sku_count += 1

    evidence_count = 0
    findings = list(report.get("findings") or [])
    for finding in findings:
        if finding.get("type") != "product_mismatch":
            continue
        for shot in finding.get("evidence") or []:
            if evidence_count >= MAX_EVIDENCE_IMAGES:
                break
            name = _safe_evidence_name(str(shot.get("url") or ""))
            path = (evidence_dir / name) if evidence_dir and name else None
            stamp = shot.get("t")
            when = "foto del SKU emparejada" if stamp is None else f"cuadro del video en t={stamp}s"
            add(path, f"Evidencia de desajuste: {when}. {finding.get('title') or ''}".strip())
            evidence_count += 1
        if evidence_count >= MAX_EVIDENCE_IMAGES:
            break

    for pair in comparison.get("pairs") or []:
        if evidence_count >= MAX_EVIDENCE_IMAGES:
            break
        if not pair.get("mismatch"):
            continue
        frame_name = _safe_evidence_name(str(pair.get("frame_url") or ""))
        ref_name = _safe_evidence_name(str(pair.get("reference_url") or ""))
        if evidence_dir and ref_name:
            add(evidence_dir / ref_name, f"SKU emparejado con el cuadro en t={pair.get('t')}s")
        if evidence_dir and frame_name:
            add(
                evidence_dir / frame_name,
                f"Cuadro del video con desajuste en t={pair.get('t')}s",
            )
            evidence_count += 1
    return images


def report_for_model(report: dict) -> dict:
    """Copia del informe sin el bloque de corrección, para no realimentarlo."""
    payload = {
        "filename": report.get("filename"),
        "summary": report.get("summary"),
        "category": report.get("category"),
        "global_risk_score": report.get("global_risk_score"),
        "safety_score": report.get("safety_score"),
        "detector_confidence": report.get("detector_confidence"),
        "metadata": report.get("metadata"),
        "findings": report.get("findings"),
        "checklist": report.get("checklist"),
        "modules": report.get("modules"),
        "limitations": report.get("limitations"),
        "prompt_mejora": report.get("prompt_mejora"),
        "prompt_entrada": report.get("prompt_entrada") or "",
    }
    return payload


def _user_content(report: dict, original_prompt: str, images: list[dict], retry_note: str = "") -> list[dict]:
    original_block = original_prompt or "(no se proporcionó el prompt original)"
    text = (
        "Informe completo del video (JSON). Incluye hallazgos de todos los módulos, "
        "métricas de movimiento del presentador, lista de verificación y comparación con la ficha.\n\n"
        + json.dumps(report_for_model(report), ensure_ascii=False)
        + "\n\nPrompt original con el que se generó el video:\n"
        + original_block
        + "\n\nLas imágenes siguientes son las fotos de la ficha (SKU) y, si hay desajuste, "
        "el cuadro del video junto a la foto del SKU emparejado. Describe el diseño exacto que ves. "
        "prompt_corregido debe ir en inglés, empezar por Variants: y listar SOLO las variantes "
        "reales de la ficha, no las fotos de galería ni URLs. Fuera de ese bloque, nombra cada "
        "reloj solo como Variant N (nombre) y di qué variante hay en cada toma. "
        "analisis y cambios van en español."
        + (
            "\n\nDescripciones de variante ya leídas de las fotos:\n"
            + json.dumps(
                (((report.get("modules") or {}).get("product") or {}).get("comparison") or {}).get("variant_descriptions")
                or {},
                ensure_ascii=False,
            )
        )
    )
    if retry_note:
        text += "\n\n" + retry_note
    content: list[dict] = [{"type": "text", "text": text}]
    for item in images:
        content.append({"type": "text", "text": item["label"]})
        content.append(_image_part(item["b64"]))
    return content


def _api_error_message(response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return (response.text or "").strip()[:240]
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict):
        return str(error.get("message") or error.get("code") or "").strip()[:240]
    return (response.text or "").strip()[:240]


def call_prompt_model(content: list[dict]) -> dict:
    settings = get_settings()
    if not settings.openai_api_key:
        return {"status": "unavailable", "detail": NOTICE_NO_KEY, "payload": None}
    import httpx

    from app.openai_chat import post_chat_completions
    from app.providers.sequence_contract import extract_openai_message_text

    model = prompt_model()
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        "max_completion_tokens": 8000,
        "response_format": {"type": "json_object"},
    }
    try:
        response = post_chat_completions(settings.openai_api_key, body, timeout=180)
        if response.status_code >= 400 and "response_format" in (response.text or "").lower():
            retry_body = dict(body)
            retry_body.pop("response_format", None)
            response = post_chat_completions(settings.openai_api_key, retry_body, timeout=180)
    except httpx.TimeoutException:
        return {
            "status": "error",
            "detail": (
                f"El modelo {model} no respondió a tiempo (timeout de 180 s). "
                "Se usa la plantilla del informe."
            ),
            "payload": None,
        }
    except httpx.HTTPError as exc:
        return {
            "status": "error",
            "detail": (
                f"No se pudo contactar al modelo {model}: {exc.__class__.__name__}. "
                "Se usa la plantilla del informe."
            ),
            "payload": None,
        }
    if response.status_code >= 400:
        extra = _api_error_message(response)
        suffix = f" {extra}" if extra else ""
        return {
            "status": "error",
            "detail": (
                f"El modelo {model} respondió HTTP {response.status_code}.{suffix} "
                "Se usa la plantilla del informe."
            ),
            "payload": None,
        }
    try:
        message_obj = response.json()["choices"][0]["message"]
        message = extract_openai_message_text(message_obj)
        payload = _parse_model_json(message)
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return {
            "status": "error",
            "detail": (
                f"El modelo {model} no devolvió un análisis usable. "
                "Se usa la plantilla del informe."
            ),
            "payload": None,
        }
    return {"status": "ok", "detail": f"Análisis con {model}.", "payload": payload, "model": model}


def _normalize_changes(value) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [sanitize_generated_text(value)]
    if not isinstance(value, list):
        return []
    lines = []
    for item in value:
        text = sanitize_generated_text(str(item or ""))
        if text:
            lines.append(text)
    return lines


def _prompt_violations(prompt: str) -> bool:
    return (
        contains_forbidden_aspect(prompt)
        or contains_at_tag(prompt)
        or len(prompt) > MAX_PROMPT_CHARS
        or contains_edit_language(prompt)
        or not variants_block_first(prompt)
        or mostly_spanish(prompt)
        or contains_placeholder_design(prompt)
        or contains_asset_reference(prompt)
        or not shots_use_variant_variables(prompt)
    )


def _fallback_block(report: dict, original_prompt: str, notice: str) -> dict:
    template = report.get("prompt_mejora") or build_improvement_prompt(report, original_prompt)
    if _prompt_violations(template) or not variants_block_first(template):
        template = build_improvement_prompt(report, original_prompt)
    cleaned = enforce_prompt_rules(repair_generation_prompt(template, report))
    return {
        "status": "fallback",
        "source": "plantilla",
        "notice": notice,
        "analisis": (
            "No se ejecutó el análisis con el modelo. "
            "El texto de abajo es la plantilla armada solo con los hallazgos del informe."
        ),
        "prompt_corregido": cleaned,
        "cambios": [],
        "sin_prompt_original": not bool(original_prompt),
        "prompt_entrada": original_prompt,
        "char_count": len(cleaned),
        "char_limit": MAX_PROMPT_CHARS,
        "model": None,
    }


def _success_block(
    report: dict,
    original_prompt: str,
    payload: dict,
    model: str | None,
) -> dict | None:
    analisis = sanitize_generated_text(str(payload.get("analisis") or payload.get("análisis") or ""))
    prompt = enforce_prompt_rules(str(payload.get("prompt_corregido") or payload.get("prompt") or ""))
    if not analisis or not prompt:
        return None
    if _prompt_violations(prompt):
        return None
    changes = _normalize_changes(payload.get("cambios") or payload.get("cambios_vs_tu_prompt"))
    missing_original = not bool(original_prompt)
    notice = NOTICE_NO_ORIGINAL if missing_original else ""
    if missing_original and NOTICE_NO_ORIGINAL not in analisis:
        analisis = NOTICE_NO_ORIGINAL + " " + analisis
    return {
        "status": "ok",
        "source": "openai",
        "notice": notice,
        "analisis": analisis,
        "prompt_corregido": prompt,
        "cambios": changes if original_prompt else [],
        "sin_prompt_original": missing_original,
        "prompt_entrada": original_prompt,
        "char_count": len(prompt),
        "char_limit": MAX_PROMPT_CHARS,
        "model": model or prompt_model(),
    }


def build_prompt_correction(
    report: dict,
    *,
    original_prompt: str | None = None,
    evidence_dir: Path | None = None,
    product_refs: list | None = None,
    call_fn=None,
) -> dict:
    original = clip_original_prompt(original_prompt if original_prompt is not None else report.get("prompt_entrada"))
    settings = get_settings()
    caller = call_fn
    # El prompt corregido solo depende de OPENAI_API_KEY. No mira allow_external_ai
    # ni AI_PROVIDER: esos interruptores son del módulo de video.
    if caller is None:
        if not settings.openai_api_key:
            return _fallback_block(report, original, NOTICE_NO_KEY)
        caller = call_prompt_model

    images = collect_prompt_images(report, evidence_dir, product_refs)
    retry_note = ""
    last_error = NOTICE_CALL_FAILED
    kept: dict | None = None
    for attempt in range(MAX_ATTEMPTS):
        content = _user_content(report, original, images, retry_note=retry_note)
        result = caller(content)
        if not isinstance(result, dict):
            last_error = NOTICE_CALL_FAILED
            continue
        if result.get("status") == "unavailable":
            return _fallback_block(report, original, result.get("detail") or NOTICE_NO_KEY)
        if result.get("status") != "ok" or not result.get("payload"):
            last_error = result.get("detail") or NOTICE_CALL_FAILED
            retry_note = "La respuesta anterior no se pudo usar. Devuelve solo el JSON pedido."
            continue
        payload = result["payload"]
        raw_prompt = str(payload.get("prompt_corregido") or payload.get("prompt") or "")
        violated = _prompt_violations(raw_prompt)
        block = _success_block(report, original, payload, result.get("model"))
        if violated:
            retry_note = (
                "La respuesta anterior no cumplió las reglas. "
                "Reescribe prompt_corregido en inglés, desde cero: empieza por Variants:, "
                "lista solo las variantes reales con diseño concreto de la foto, "
                "nombra cada reloj como Variant N (nombre), di qué variante hay en cada toma, "
                "máximo 4000 caracteres, sin 9:16, sin URL, sin hashes, sin etiquetas con @ "
                "y sin decir qué tramo conservar o cortar. analisis y cambios siguen en español."
            )
            if block:
                kept = block
            if attempt < MAX_ATTEMPTS - 1:
                continue
            repaired = repair_generation_prompt(enforce_prompt_rules(raw_prompt), report)
            repaired_payload = dict(payload)
            repaired_payload["prompt_corregido"] = repaired
            repaired_block = _success_block(report, original, repaired_payload, result.get("model"))
            if repaired_block:
                return repaired_block
            if kept:
                return kept
            last_error = NOTICE_CALL_FAILED
            break
        if not block:
            last_error = NOTICE_CALL_FAILED
            retry_note = "Faltó analisis o prompt_corregido. Devuelve el JSON completo."
            continue
        if len(block["prompt_corregido"]) > TARGET_PROMPT_CHARS and attempt == 0:
            kept = block
            retry_note = (
                "El prompt anterior quedó largo. Reescríbelo en 3000 caracteres o menos, "
                "sin perder los detalles del SKU ni las correcciones."
            )
            continue
        if kept and len(block["prompt_corregido"]) > len(kept["prompt_corregido"]):
            return kept
        return block
    if kept:
        return kept
    notice = last_error if last_error else NOTICE_CALL_FAILED
    if NOTICE_CALL_FAILED not in notice and "plantilla" not in notice.lower():
        notice = f"{notice} {NOTICE_CALL_FAILED}"
    return _fallback_block(report, original, notice)


def attach_prompt_correction(
    report: dict,
    *,
    original_prompt: str | None = None,
    evidence_dir: Path | None = None,
    product_refs: list | None = None,
    call_fn=None,
    allow_model: bool = True,
) -> dict:
    """Añade prompt_entrada y prompt_correccion. No toca el puntaje."""
    if not report:
        return report
    updated = dict(report)
    original = clip_original_prompt(
        original_prompt if original_prompt is not None else updated.get("prompt_entrada")
    )
    updated["prompt_entrada"] = original
    existing = updated.get("prompt_correccion") or {}
    existing_prompt = str(existing.get("prompt_corregido") or "")
    legacy = bool(existing_prompt) and (
        existing_prompt.lstrip().startswith("Variantes:") or mostly_spanish(existing_prompt)
    )
    if existing and original_prompt is None and call_fn is None and not legacy:
        return updated
    if not allow_model and call_fn is None:
        notice = NOTICE_NO_KEY if not get_settings().openai_api_key else (
            "Este informe se abrió sin volver a llamar al modelo. "
            "Se muestra el prompt de plantilla armado con el informe."
        )
        updated["prompt_mejora"] = build_improvement_prompt(updated, original)
        updated["prompt_correccion"] = _fallback_block(updated, original, notice)
        return updated
    updated["prompt_mejora"] = build_improvement_prompt(updated, original)
    updated["prompt_correccion"] = build_prompt_correction(
        updated,
        original_prompt=original,
        evidence_dir=evidence_dir,
        product_refs=product_refs,
        call_fn=call_fn,
    )
    return updated
