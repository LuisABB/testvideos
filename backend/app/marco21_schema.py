"""Esquema normalizado Marco 2.1 IA: true | false | unknown (nunca null≈false)."""

from __future__ import annotations

import json
import re
from typing import Any

# Campos canónicos (inglés) + alias desde el schema español del prompt.
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "person_visible": ("person_visible", "persona_real"),
    "person_moving": ("person_moving", "persona_se_mueve"),
    "physical_product_visible": ("physical_product_visible", "producto_fisico"),
    "product_moving": ("product_moving", "producto_se_mueve"),
    "person_interacting_with_product": (
        "person_interacting_with_product",
        "interaccion_persona_producto",
    ),
    "camera_moving": ("camera_moving", "solo_movimiento_camara"),
    "background_moving": ("background_moving", "fondo_cambia"),
    "static_image_detected": (
        "static_image_detected",
        "usa_fotografias",
        "congelamientos_prolongados",
    ),
    "slideshow_detected": ("slideshow_detected", "slideshow"),
    "repeated_frames_detected": ("repeated_frames_detected", "imagenes_repetidas", "loops"),
    "screen_recording_detected": (
        "screen_recording_detected",
        "fotos_pantalla_completa",
    ),
}

CANONICAL_BOOL_FIELDS = tuple(FIELD_ALIASES.keys())

STATE_TRUE = "true"
STATE_FALSE = "false"
STATE_UNKNOWN = "unknown"


def ternary_state(value: Any) -> str:
    """Mapea un valor a true|false|unknown. None/ausente → unknown (no false)."""
    if value is None:
        return STATE_UNKNOWN
    if isinstance(value, bool):
        return STATE_TRUE if value else STATE_FALSE
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "si", "sí", "1"}:
            return STATE_TRUE
        if lowered in {"false", "no", "0"}:
            return STATE_FALSE
        if lowered in {"null", "none", "unknown", "n/a", ""}:
            return STATE_UNKNOWN
    if isinstance(value, (int, float)) and value in (0, 1):
        return STATE_TRUE if value == 1 else STATE_FALSE
    return STATE_UNKNOWN


def _first_present(raw: dict, aliases: tuple[str, ...]) -> Any:
    for key in aliases:
        if key in raw and raw[key] is not None:
            return raw[key]
        # Explicit null in JSON still counts as "present but unknown"
        if key in raw and raw[key] is None:
            return None
    return None


def _field_presence(raw: dict, aliases: tuple[str, ...]) -> str:
    for key in aliases:
        if key in raw:
            return "present"
    return "absent"


def normalize_segments(raw: dict) -> tuple[list[dict], list[dict]]:
    hallazgos = raw.get("hallazgos") or raw.get("evidence_timestamps") or []
    if not isinstance(hallazgos, list):
        hallazgos = []
    static, dynamic = [], []
    for item in hallazgos:
        if not isinstance(item, dict):
            continue
        start = item.get("timestamp_inicio", item.get("start_s", item.get("inicio")))
        end = item.get("timestamp_fin", item.get("end_s", item.get("fin")))
        try:
            duration = item.get("duracion_s")
            if duration is None and start is not None and end is not None:
                duration = float(end) - float(start)
        except (TypeError, ValueError):
            duration = None
        seg = {
            "start_s": start,
            "end_s": end,
            "duration_s": duration,
            "description": item.get("descripcion_visual") or item.get("description") or item.get("visual_description"),
            "characteristic": item.get("caracteristica") or item.get("characteristic"),
            "confidence": item.get("nivel_confianza", item.get("confidence")),
            "evidence": item.get("evidencia") or item.get("evidence"),
        }
        label = " ".join(
            str(seg.get(k) or "") for k in ("characteristic", "description")
        ).lower()
        if any(
            token in label
            for token in ("foto", "static", "estatic", "still", "slideshow", "congel", "quiet")
        ):
            static.append(seg)
        else:
            dynamic.append(seg)
    return static, dynamic


def normalize_provider_payload(raw: dict | None, *, provider: str | None = None) -> dict:
    """Normaliza respuesta de proveedor al esquema canónico."""
    raw = raw or {}
    parse_error = bool(raw.get("parse_error"))
    fields = {}
    discarded = []
    recognized = []
    absent = []

    for canon, aliases in FIELD_ALIASES.items():
        presence = _field_presence(raw, aliases)
        value = _first_present(raw, aliases)
        # static_image_detected: OR of aliases when any known true; false only if all present false
        if canon == "static_image_detected":
            states = []
            for alias in aliases:
                if alias in raw:
                    states.append(ternary_state(raw.get(alias)))
            if not states:
                state = STATE_UNKNOWN
                presence = "absent"
            elif STATE_TRUE in states:
                state = STATE_TRUE
            elif all(s == STATE_FALSE for s in states):
                state = STATE_FALSE
            else:
                state = STATE_UNKNOWN
        elif canon == "repeated_frames_detected":
            states = [ternary_state(raw.get(a)) for a in aliases if a in raw]
            if not states:
                state = STATE_UNKNOWN
                presence = "absent"
            elif STATE_TRUE in states:
                state = STATE_TRUE
            elif all(s == STATE_FALSE for s in states):
                state = STATE_FALSE
            else:
                state = STATE_UNKNOWN
        elif canon == "background_moving":
            # Prefer fondo_cambia; invert fondo_estatico if only that exists
            if "fondo_cambia" in raw or "background_moving" in raw:
                state = ternary_state(_first_present(raw, ("background_moving", "fondo_cambia")))
            elif "fondo_estatico" in raw:
                base = ternary_state(raw.get("fondo_estatico"))
                state = (
                    STATE_FALSE
                    if base == STATE_TRUE
                    else STATE_TRUE
                    if base == STATE_FALSE
                    else STATE_UNKNOWN
                )
            else:
                state = STATE_UNKNOWN
                presence = "absent"
        else:
            state = ternary_state(value) if presence == "present" else STATE_UNKNOWN

        fields[canon] = {
            "state": state,
            "source_aliases": list(aliases),
            "presence": presence if presence == "absent" else "present",
            "raw_value": value if presence != "absent" else None,
        }
        if presence == "absent":
            absent.append(canon)
        else:
            recognized.append(canon)

    known_raw_keys = set()
    for aliases in FIELD_ALIASES.values():
        known_raw_keys.update(aliases)
    known_raw_keys.update(
        {
            "presentacion_reloj",
            "visual_description",
            "movimiento_humano_nivel",
            "movimiento_producto_nivel",
            "movimiento_real",
            "movimiento_artificial",
            "tipo_transiciones",
            "zoom_artificial",
            "transiciones_simulan_movimiento",
            "segmentos_fotografia_count",
            "duracion_estaticos_total_s",
            "tramo_quieto_max_s",
            "duracion_dinamica_s",
            "proporcion_dinamica",
            "caracteristicas_recurrentes",
            "confianza_global",
            "confidence",
            "hallazgos",
            "evidence_timestamps",
            "limitations",
            "parse_error",
            "texto",
            "partial_extract",
            "repair_mode",
        }
    )
    for key in raw:
        if key not in known_raw_keys:
            discarded.append(key)

    static_segments, dynamic_segments = normalize_segments(raw)
    evidence = []
    for seg in static_segments + dynamic_segments:
        evidence.append(seg)

    confidence = raw.get("confidence", raw.get("confianza_global"))
    try:
        confidence = float(confidence) if confidence is not None else None
    except (TypeError, ValueError):
        confidence = None

    limitations = raw.get("limitations")
    if limitations is None:
        limitations = []
        if parse_error:
            limitations.append("parse_error en la respuesta cruda")
        if raw.get("repair_mode"):
            limitations.append(f"JSON recuperado en modo {raw.get('repair_mode')}")
        if raw.get("partial_extract"):
            limitations.append("extracción parcial de campos")

    return {
        "provider": provider,
        "parse_error": parse_error,
        "fields": fields,
        "recognized_fields": recognized,
        "absent_fields": absent,
        "discarded_fields": discarded,
        "static_segments": static_segments,
        "dynamic_segments": dynamic_segments,
        "evidence_timestamps": evidence,
        "visual_description": raw.get("visual_description") or raw.get("presentacion_reloj"),
        "confidence": confidence,
        "limitations": limitations if isinstance(limitations, list) else [str(limitations)],
        "legacy_raw_keys": sorted(raw.keys()),
    }


def coverage_of_fields(normalized: dict) -> dict:
    fields = normalized.get("fields") or {}
    known = sum(1 for item in fields.values() if item.get("state") != STATE_UNKNOWN)
    total = len(fields) or 1
    return {
        "known": known,
        "unknown": total - known,
        "total": total,
        "coverage": round(known / total, 4),
    }
