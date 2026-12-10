"""Marco 2.1.1-exp — esquema por segmento, coherencia narrativa y conteos por fenómeno.

No modifica umbrales de producción ni Marco 2.0.0.
No convierte detecciones en infracciones.
No inventa campos faltantes en reproceso offline.
"""

from __future__ import annotations

import re
from typing import Any

EXPERIMENTAL_VERSION_V211 = "2.1.1-exp"

TIPO_VISUAL = (
    "foto_estatica",
    "video_real",
    "video_congelado",
    "zoom_sobre_foto",
    "diapositiva",
    "composicion_grafica",
    "indeterminado",
)

NIVEL_MOVIMIENTO = ("ninguno", "leve", "medio", "alto", "indeterminado")

FENOMENOS = (
    "fotografia_fija",
    "diapositivas",
    "congelamientos",
    "plano_real_poco_movimiento",
    "movimiento_fisico_producto",
    "movimiento_humano",
)

# Provenance tags for derived fields
PROV_EXPLICITO = "explicito"
PROV_NARRATIVA = "derivado_narrativa"
PROV_BOOL_GLOBAL = "derivado_booleano_global"
PROV_HALLAZGO = "derivado_hallazgo"
PROV_NO_RECUPERABLE = "no_recuperable"
PROV_DEFAULT = "default_indeterminado"

_PHOTO_RE = re.compile(
    r"fotograf[ií]a|foto\s+fija|foto\s+est[aá]tica|imagen\s+fija|"
    r"still\s*frame|pantalla\s+completa.*foto|foto.*pantalla|"
    r"producto_estatico|usa_fotograf",
    re.I,
)
_SLIDE_RE = re.compile(
    r"slideshow|diapositiva|cat[aá]logo|secuencia\s+de\s+fotos|"
    r"varias\s+fotograf|montaje\s+de\s+fotos|presentaci[oó]n\s+de\s+fotos",
    re.I,
)
_FREEZE_RE = re.compile(
    r"congelad|freeze|fotograma\s+congel|frame\s+congel|"
    r"pausad[oa]\s+el\s+video|video_congel",
    re.I,
)
_ZOOM_PHOTO_RE = re.compile(
    r"zoom\s+(sobre|en|digital).*foto|zoom_artificial|acercamiento\s+digital\s+sobre\s+foto|"
    r"zoom_sobre_foto|ampliaci[oó]n\s+sobre\s+fotograf",
    re.I,
)
_GRAPHIC_RE = re.compile(
    r"composici[oó]n\s+gr[aá]fica|gr[aá]fico|texto\s+superpuesto|"
    r"overlay|mockup|render\s+3d|cgi",
    re.I,
)
_VIDEO_REAL_RE = re.compile(
    r"video\s+real|grabaci[oó]n\s+real|persona\s+real|mano\s+con\s+reloj|"
    r"interacci[oó]n|gira\s+la\s+mu[nñ]eca|mueve\s+el\s+brazo|"
    r"producto_se_mueve|movimiento\s+f[ií]sico",
    re.I,
)
_STATIC_PRODUCT_RE = re.compile(
    r"completamente\s+inmóvil|totalmente\s+est[aá]tic|sin\s+movimiento\s+detectable|"
    r"posici[oó]n\s+id[eé]ntica|reloj\s+inmóvil|producto\s+inmóvil|"
    r"permanece\s+inmóvil|queda\s+fijo|no\s+se\s+mueve",
    re.I,
)
_CAM_ONLY_RE = re.compile(
    r"solo\s+movimiento\s+de\s+c[aá]mara|pan\b|tilt\b|encuadre\s+cambia|"
    r"c[aá]mara\s+se\s+mueve|travelling|dolly",
    re.I,
)
_LOW_MOTION_RE = re.compile(
    r"poco\s+movimiento|movimiento\s+leve|casi\s+est[aá]tic|plano\s+quieto|"
    r"tramo\s+quieto|variaci[oó]n\s+baja",
    re.I,
)
_PRODUCT_MOTION_RE = re.compile(
    r"reloj\s+gira|producto\s+gira|gira\s+el\s+reloj|manecillas|"
    r"mueve\s+el\s+reloj|rotaci[oó]n\s+del\s+producto|producto\s+se\s+mueve",
    re.I,
)
_PERSON_MOTION_RE = re.compile(
    r"persona\s+se\s+mueve|brazo\s+se\s+mueve|mano\s+se\s+mueve|"
    r"gira\s+la\s+mu[nñ]eca|camina|gesto|interacci[oó]n",
    re.I,
)
_CAMERA_MOTION_AS_PRODUCT_RE = re.compile(
    r"acercamiento|zoom|corte|cambio\s+de\s+plano|encuadre|"
    r"ocupan\s+m[aá]s\s+espacio|tama[nñ]o\s+en\s+el\s+encuadre",
    re.I,
)


def _text_blob(*parts: Any) -> str:
    return " ".join(str(p) for p in parts if p is not None)


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clamp_nivel(value: Any) -> str:
    if value is None:
        return "indeterminado"
    text = str(value).strip().lower()
    aliases = {
        "ninguno": "ninguno",
        "none": "ninguno",
        "0": "ninguno",
        "bajo": "leve",
        "leve": "leve",
        "low": "leve",
        "medio": "medio",
        "medium": "medio",
        "alto": "alto",
        "high": "alto",
        "indeterminado": "indeterminado",
        "unknown": "indeterminado",
        "null": "indeterminado",
    }
    return aliases.get(text, "indeterminado")


def _bool_or_null(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "yes", "si", "sí", "1"}:
            return True
        if low in {"false", "no", "0"}:
            return False
        return None
    return None


def infer_tipo_visual(text: str, globals_: dict | None = None) -> tuple[str, str]:
    """Infere tipo_visual desde narrativa/labels. No inventa si no hay señal."""
    globals_ = globals_ or {}
    blob = text or ""

    if _ZOOM_PHOTO_RE.search(blob) or (
        globals_.get("zoom_artificial") is True and _PHOTO_RE.search(blob)
    ):
        return "zoom_sobre_foto", PROV_NARRATIVA
    if _FREEZE_RE.search(blob):
        return "video_congelado", PROV_NARRATIVA
    if _SLIDE_RE.search(blob) or globals_.get("slideshow") is True:
        # Prefer narrative; global slideshow alone is weaker
        if _SLIDE_RE.search(blob):
            return "diapositiva", PROV_NARRATIVA
        return "diapositiva", PROV_BOOL_GLOBAL
    if _GRAPHIC_RE.search(blob):
        return "composicion_grafica", PROV_NARRATIVA
    if _PHOTO_RE.search(blob) or globals_.get("usa_fotografias") is True:
        if _PHOTO_RE.search(blob):
            return "foto_estatica", PROV_NARRATIVA
        # Boolean alone without narrative support → still mark but weaker provenance
        if _STATIC_PRODUCT_RE.search(blob) or "estatic" in blob.lower():
            return "foto_estatica", PROV_BOOL_GLOBAL
        return "foto_estatica", PROV_BOOL_GLOBAL
    if _VIDEO_REAL_RE.search(blob) or globals_.get("movimiento_real") is True:
        if _VIDEO_REAL_RE.search(blob):
            return "video_real", PROV_NARRATIVA
        return "video_real", PROV_BOOL_GLOBAL
    if _LOW_MOTION_RE.search(blob) and not _PHOTO_RE.search(blob):
        return "video_real", PROV_NARRATIVA
    return "indeterminado", PROV_DEFAULT


def infer_movimiento(
    text: str,
    *,
    kind: str,
    global_nivel: Any = None,
    global_bool: Any = None,
) -> tuple[str, str]:
    """Infere nivel de movimiento. No confunde zoom/corte con movimiento del producto."""
    blob = text or ""
    explicit = _clamp_nivel(global_nivel)

    if kind == "producto":
        # Narrativa manda sobre el booleano/nivel global cuando hay señal clara
        if _STATIC_PRODUCT_RE.search(blob):
            return "ninguno", PROV_NARRATIVA
        if _PRODUCT_MOTION_RE.search(blob):
            return "medio", PROV_NARRATIVA
        # Zoom/corte/encuadre ≠ movimiento físico del reloj (no heredar nivel global)
        if _CAMERA_MOTION_AS_PRODUCT_RE.search(blob) and not _PRODUCT_MOTION_RE.search(blob):
            return "ninguno", PROV_NARRATIVA
        if explicit != "indeterminado":
            return explicit, PROV_BOOL_GLOBAL
        if global_bool is True:
            return "medio", PROV_BOOL_GLOBAL
        if global_bool is False:
            return "ninguno", PROV_BOOL_GLOBAL
        return "indeterminado", PROV_NO_RECUPERABLE

    if kind == "persona":
        if _PERSON_MOTION_RE.search(blob):
            return "medio", PROV_NARRATIVA
        if re.search(r"persona\s+inmóvil|sin\s+persona|no\s+hay\s+persona", blob, re.I):
            return "ninguno", PROV_NARRATIVA
        if explicit != "indeterminado":
            return explicit, PROV_BOOL_GLOBAL
        if global_bool is True:
            return "medio", PROV_BOOL_GLOBAL
        if global_bool is False:
            return "ninguno", PROV_BOOL_GLOBAL
        return "indeterminado", PROV_NO_RECUPERABLE

    if kind == "camara":
        if _CAM_ONLY_RE.search(blob) or re.search(r"\bzoom\b|acercamiento|pan\b", blob, re.I):
            return "medio", PROV_NARRATIVA
        if explicit != "indeterminado":
            return explicit, PROV_BOOL_GLOBAL
        if global_bool is True:
            return "medio", PROV_BOOL_GLOBAL
        if global_bool is False:
            return "ninguno", PROV_BOOL_GLOBAL
        return "indeterminado", PROV_NO_RECUPERABLE

    if kind == "fondo":
        if re.search(r"fondo\s+est[aá]tico|fondo\s+fijo", blob, re.I):
            return "ninguno", PROV_NARRATIVA
        if re.search(r"fondo\s+cambia|fondo\s+se\s+mueve", blob, re.I):
            return "medio", PROV_NARRATIVA
        if explicit != "indeterminado":
            return explicit, PROV_BOOL_GLOBAL
        if global_bool is True:
            return "medio", PROV_BOOL_GLOBAL
        if global_bool is False:
            return "ninguno", PROV_BOOL_GLOBAL
        return "indeterminado", PROV_NO_RECUPERABLE

    return "indeterminado", PROV_NO_RECUPERABLE


def empty_segment(
    *,
    inicio: float | None = None,
    fin: float | None = None,
) -> dict:
    return {
        "inicio": inicio,
        "fin": fin,
        "tipo_visual": "indeterminado",
        "movimiento_camara": "indeterminado",
        "movimiento_persona": "indeterminado",
        "movimiento_producto": "indeterminado",
        "movimiento_fondo": "indeterminado",
        "interaccion_persona_producto": None,
        "evidencia_visual": None,
        "confianza": None,
        "limitaciones": [],
        "descripcion": None,
        "caracteristica_original": None,
        "provenance": {},
        "campos_no_recuperables": [],
    }


def hallazgo_to_segment(hallazgo: dict, globals_: dict | None = None) -> dict:
    """Convierte un hallazgo legacy al esquema 2.1.1. Conserva timestamps originales."""
    globals_ = globals_ or {}
    inicio = _as_float(
        hallazgo.get("inicio", hallazgo.get("timestamp_inicio", hallazgo.get("start_s")))
    )
    fin = _as_float(hallazgo.get("fin", hallazgo.get("timestamp_fin", hallazgo.get("end_s"))))
    descripcion = hallazgo.get("descripcion_visual") or hallazgo.get("descripcion") or hallazgo.get("description")
    caracteristica = hallazgo.get("caracteristica") or hallazgo.get("characteristic")
    evidencia = hallazgo.get("evidencia") or hallazgo.get("evidence") or hallazgo.get("evidencia_visual")
    relacion = hallazgo.get("relacion_still_frame")
    confianza = _as_float(hallazgo.get("nivel_confianza", hallazgo.get("confianza", hallazgo.get("confidence"))))
    interaccion = hallazgo.get("interaccion_persona_producto")
    if interaccion is None:
        interaccion = globals_.get("interaccion_persona_producto")

    blob = _text_blob(descripcion, caracteristica, evidencia, relacion)
    tipo, tipo_prov = infer_tipo_visual(blob, globals_)
    mov_cam, cam_prov = infer_movimiento(
        blob, kind="camara", global_bool=globals_.get("solo_movimiento_camara")
    )
    mov_per, per_prov = infer_movimiento(
        blob,
        kind="persona",
        global_nivel=globals_.get("movimiento_humano_nivel"),
        global_bool=globals_.get("persona_se_mueve"),
    )
    mov_prod, prod_prov = infer_movimiento(
        blob,
        kind="producto",
        global_nivel=globals_.get("movimiento_producto_nivel"),
        global_bool=globals_.get("producto_se_mueve"),
    )
    fondo_bool = globals_.get("fondo_cambia")
    if fondo_bool is None and globals_.get("fondo_estatico") is not None:
        fondo_bool = not bool(globals_.get("fondo_estatico"))
    mov_fondo, fondo_prov = infer_movimiento(blob, kind="fondo", global_bool=fondo_bool)

    limitaciones = []
    no_rec = []
    provenance = {
        "tipo_visual": tipo_prov,
        "movimiento_camara": cam_prov,
        "movimiento_persona": per_prov,
        "movimiento_producto": prod_prov,
        "movimiento_fondo": fondo_prov,
        "interaccion_persona_producto": (
            PROV_EXPLICITO
            if hallazgo.get("interaccion_persona_producto") is not None
            else PROV_BOOL_GLOBAL
            if globals_.get("interaccion_persona_producto") is not None
            else PROV_NO_RECUPERABLE
        ),
        "inicio": PROV_EXPLICITO if inicio is not None else PROV_NO_RECUPERABLE,
        "fin": PROV_EXPLICITO if fin is not None else PROV_NO_RECUPERABLE,
        "evidencia_visual": PROV_EXPLICITO if evidencia else PROV_NO_RECUPERABLE,
        "confianza": PROV_EXPLICITO if confianza is not None else PROV_NO_RECUPERABLE,
    }
    for key, prov in provenance.items():
        if prov == PROV_NO_RECUPERABLE:
            no_rec.append(key)
    if tipo == "indeterminado":
        limitaciones.append("tipo_visual no recuperable con certeza desde la respuesta original")
    if prod_prov == PROV_NARRATIVA and _CAMERA_MOTION_AS_PRODUCT_RE.search(blob):
        limitaciones.append(
            "cambios de encuadre/zoom/corte no se interpretan como movimiento físico del reloj"
        )

    # Explicit structured fields if already present (future API responses)
    if hallazgo.get("tipo_visual") in TIPO_VISUAL:
        tipo = hallazgo["tipo_visual"]
        provenance["tipo_visual"] = PROV_EXPLICITO
        if "tipo_visual" in no_rec:
            no_rec.remove("tipo_visual")
    for field, key in (
        ("movimiento_camara", "movimiento_camara"),
        ("movimiento_persona", "movimiento_persona"),
        ("movimiento_producto", "movimiento_producto"),
        ("movimiento_fondo", "movimiento_fondo"),
    ):
        if hallazgo.get(field) in NIVEL_MOVIMIENTO:
            if field == "movimiento_camara":
                mov_cam = hallazgo[field]
            elif field == "movimiento_persona":
                mov_per = hallazgo[field]
            elif field == "movimiento_producto":
                mov_prod = hallazgo[field]
            else:
                mov_fondo = hallazgo[field]
            provenance[key] = PROV_EXPLICITO
            if key in no_rec:
                no_rec.remove(key)

    return {
        "inicio": inicio,
        "fin": fin,
        "tipo_visual": tipo,
        "movimiento_camara": mov_cam,
        "movimiento_persona": mov_per,
        "movimiento_producto": mov_prod,
        "movimiento_fondo": mov_fondo,
        "interaccion_persona_producto": _bool_or_null(interaccion),
        "evidencia_visual": evidencia,
        "confianza": confianza,
        "limitaciones": limitaciones,
        "descripcion": descripcion,
        "caracteristica_original": caracteristica,
        "relacion_still_frame": relacion,
        "provenance": provenance,
        "campos_no_recuperables": no_rec,
    }


def validate_segment_coherence(segment: dict, globals_: dict | None = None) -> list[dict]:
    """Detecta contradicciones. No corrige silenciosamente ni inventa el valor correcto."""
    globals_ = globals_ or {}
    issues: list[dict] = []
    blob = _text_blob(
        segment.get("descripcion"),
        segment.get("caracteristica_original"),
        segment.get("evidencia_visual"),
        segment.get("relacion_still_frame"),
    )
    tipo = segment.get("tipo_visual")
    mov_prod = segment.get("movimiento_producto")
    mov_per = segment.get("movimiento_persona")
    mov_cam = segment.get("movimiento_camara")

    def add(code: str, detalle: str) -> None:
        issues.append(
            {
                "tipo": "inconsistencia_modelo",
                "codigo": code,
                "detalle": detalle,
                "inicio": segment.get("inicio"),
                "fin": segment.get("fin"),
                "tipo_visual": tipo,
            }
        )

    if _STATIC_PRODUCT_RE.search(blob) and mov_prod in {"medio", "alto"}:
        add(
            "narrativa_inmovil_vs_movimiento_producto",
            "La narrativa indica producto inmóvil pero movimiento_producto es medio/alto.",
        )
    if _PHOTO_RE.search(blob) and tipo == "video_real":
        add(
            "narrativa_foto_vs_tipo_video_real",
            "La narrativa habla de fotografía pero tipo_visual=video_real.",
        )
    if _PHOTO_RE.search(blob) and globals_.get("slideshow") is False and globals_.get("usa_fotografias") is False:
        add(
            "narrativa_foto_vs_bool_slideshow_false",
            "Narrativa de fotografía fija con slideshow/usa_fotografias=false.",
        )
    if _PRODUCT_MOTION_RE.search(blob) and (
        mov_prod in {"ninguno"} or globals_.get("producto_se_mueve") is False
    ):
        add(
            "narrativa_movimiento_vs_bool_producto_false",
            "Narrativa de movimiento real del producto con movimiento_producto=ninguno "
            "o producto_se_mueve=false.",
        )
    if _FREEZE_RE.search(blob) and tipo not in {"video_congelado", "foto_estatica", "indeterminado"}:
        add(
            "narrativa_freeze_vs_tipo",
            f"Narrativa de congelamiento con tipo_visual={tipo}.",
        )
    if _ZOOM_PHOTO_RE.search(blob) and tipo not in {"zoom_sobre_foto", "indeterminado"}:
        add(
            "narrativa_zoom_foto_vs_tipo",
            f"Narrativa de zoom sobre foto con tipo_visual={tipo}.",
        )
    if mov_cam in {"medio", "alto"} and mov_prod in {"medio", "alto"}:
        if _CAMERA_MOTION_AS_PRODUCT_RE.search(blob) and not _PRODUCT_MOTION_RE.search(blob):
            add(
                "camara_confundida_con_producto",
                "Movimiento de cámara/encuadre declarado también como movimiento de producto "
                "sin evidencia de movimiento físico del reloj.",
            )
    if segment.get("inicio") is not None and segment.get("fin") is not None:
        try:
            if float(segment["fin"]) < float(segment["inicio"]):
                add("timestamp_invalido", "fin < inicio.")
        except (TypeError, ValueError):
            add("timestamp_no_numerico", "Timestamps no numéricos.")
    if tipo == "foto_estatica" and mov_prod in {"medio", "alto"} and not _PRODUCT_MOTION_RE.search(blob):
        add(
            "foto_con_movimiento_producto",
            "tipo_visual=foto_estatica con movimiento_producto medio/alto sin evidencia narrativa.",
        )
    if globals_.get("slideshow") is True and tipo == "video_real" and not _VIDEO_REAL_RE.search(blob):
        add(
            "global_slideshow_vs_segmento_video",
            "Clasificación global slideshow=true choca con segmento tipado video_real sin soporte narrativo.",
        )
    # Null / contradictory globals
    if globals_.get("producto_se_mueve") is True and globals_.get("producto_se_mueve") is False:
        add("bool_contradictorio", "producto_se_mueve true y false a la vez.")
    if mov_per == "indeterminado" and mov_prod == "indeterminado" and tipo == "indeterminado":
        if not blob.strip():
            add("datos_nulos", "Segmento sin descripción ni clasificación recuperable.")

    return issues


def validate_response_coherence(raw: dict, segments: list[dict] | None = None) -> list[dict]:
    """Valida coherencia global + por segmento."""
    segments = segments if segments is not None else [
        hallazgo_to_segment(h, raw) for h in (raw.get("hallazgos") or []) if isinstance(h, dict)
    ]
    issues: list[dict] = []
    presentacion = str(raw.get("presentacion_reloj") or raw.get("visual_description") or "")
    if _PHOTO_RE.search(presentacion) and raw.get("usa_fotografias") is False and raw.get("slideshow") is False:
        issues.append(
            {
                "tipo": "inconsistencia_modelo",
                "codigo": "presentacion_foto_vs_bools_false",
                "detalle": "presentacion_reloj sugiere fotografías pero usa_fotografias/slideshow=false.",
                "inicio": None,
                "fin": None,
                "tipo_visual": None,
            }
        )
    if raw.get("movimiento_real") is True and raw.get("producto_se_mueve") is False and raw.get("persona_se_mueve") is False:
        # May be camera-only; flag for review if solo_movimiento_camara is also false
        if raw.get("solo_movimiento_camara") is False:
            issues.append(
                {
                    "tipo": "inconsistencia_modelo",
                    "codigo": "movimiento_real_sin_sujeto",
                    "detalle": "movimiento_real=true sin persona/producto/cámara en movimiento.",
                    "inicio": None,
                    "fin": None,
                    "tipo_visual": None,
                }
            )
    for seg in segments:
        issues.extend(validate_segment_coherence(seg, raw))
    return issues


def _interval(seg: dict) -> tuple[float, float] | None:
    start = _as_float(seg.get("inicio"))
    end = _as_float(seg.get("fin"))
    if start is None or end is None:
        return None
    if end < start:
        return None
    return start, end


def merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        last_s, last_e = merged[-1]
        if start <= last_e:
            merged[-1] = (last_s, max(last_e, end))
        else:
            merged.append((start, end))
    return merged


def _duration_union(segments: list[dict]) -> float:
    intervals = []
    for seg in segments:
        iv = _interval(seg)
        if iv:
            intervals.append(iv)
    return round(sum(e - s for s, e in merge_intervals(intervals)), 4)


def segment_matches_fenomeno(seg: dict, fenomeno: str) -> bool:
    tipo = seg.get("tipo_visual")
    mov_prod = seg.get("movimiento_producto")
    mov_per = seg.get("movimiento_persona")
    mov_cam = seg.get("movimiento_camara")
    if fenomeno == "fotografia_fija":
        return tipo == "foto_estatica"
    if fenomeno == "diapositivas":
        return tipo == "diapositiva"
    if fenomeno == "congelamientos":
        return tipo == "video_congelado"
    if fenomeno == "plano_real_poco_movimiento":
        if tipo not in {"video_real", "indeterminado"}:
            return False
        low = {"ninguno", "leve"}
        return mov_prod in low and mov_per in low and mov_cam in low | {"indeterminado"}
    if fenomeno == "movimiento_fisico_producto":
        return mov_prod in {"leve", "medio", "alto"}
    if fenomeno == "movimiento_humano":
        return mov_per in {"leve", "medio", "alto"}
    return False


def count_fenomenos(segments: list[dict], *, duration_s: float | None = None) -> dict:
    """Cuenta por fenómeno estructurado. Evita doble conteo temporal vía unión de intervalos."""
    duration_s = float(duration_s) if duration_s and duration_s > 0 else None
    out: dict[str, Any] = {}
    for fen in FENOMENOS:
        matched = [s for s in segments if segment_matches_fenomeno(s, fen)]
        dur = _duration_union(matched)
        prop = round(dur / duration_s, 4) if duration_s else None
        out[fen] = {
            "n_segmentos": len(matched),
            "duracion_s_union": dur,
            "proporcion": prop,
            "timestamps": [
                {"inicio": s.get("inicio"), "fin": s.get("fin")}
                for s in matched
                if s.get("inicio") is not None or s.get("fin") is not None
            ],
        }
    # Overlap note: same segment can appear in multiple phenomenon buckets by design
    # (e.g. video_real + movimiento_humano). Duration within one bucket is de-overlapped.
    out["_nota"] = (
        "Dentro de cada fenómeno, duraciones usan unión de intervalos (sin doble conteo "
        "por solapes). Un mismo segmento puede contribuir a varios fenómenos distintos."
    )
    return out


def build_fenomeno_informe(
    segments: list[dict],
    *,
    duration_s: float | None,
    inconsistencias: list[dict] | None = None,
) -> dict:
    """Informe descriptivo: no establece umbrales de sanción ni declara infracción."""
    counts = count_fenomenos(segments, duration_s=duration_s)
    has_product_motion_elsewhere = any(
        segment_matches_fenomeno(s, "movimiento_fisico_producto") for s in segments
    )
    has_human_motion = any(segment_matches_fenomeno(s, "movimiento_humano") for s in segments)
    phenomena_found = []
    for fen in FENOMENOS:
        item = counts[fen]
        if item["n_segmentos"] <= 0:
            continue
        matched = [s for s in segments if segment_matches_fenomeno(s, fen)]
        evidence = [
            {
                "inicio": s.get("inicio"),
                "fin": s.get("fin"),
                "evidencia_visual": s.get("evidencia_visual"),
                "descripcion": s.get("descripcion"),
                "tipo_visual": s.get("tipo_visual"),
            }
            for s in matched
        ]
        phenomena_found.append(
            {
                "fenomeno": fen,
                "n_segmentos": item["n_segmentos"],
                "duracion_s": item["duracion_s_union"],
                "proporcion_del_video": item["proporcion"],
                "timestamps_originales": item["timestamps"],
                "evidencia": evidence,
            }
        )
    return {
        "version_experimental": EXPERIMENTAL_VERSION_V211,
        "conteos": counts,
        "fenomenos_encontrados": phenomena_found,
        "hay_movimiento_fisico_producto_en_otros_segmentos": has_product_motion_elsewhere,
        "hay_movimiento_humano": has_human_motion,
        "inconsistencias_modelo": inconsistencias or [],
        "conclusion_operativa": (
            "Hallazgos descriptivos por fenómeno. Una fotografía aislada no demuestra "
            "incumplimiento de política. Sin umbral de sanción. No predice moderación TikTok."
        ),
        "sancion_inferida": None,
        "predice_moderacion_tiktok": False,
    }


def structured_from_raw(raw: dict, *, duration_s: float | None = None) -> dict:
    """Pipeline completo: segmentos estructurados + validación + conteos."""
    hallazgos = raw.get("hallazgos") or raw.get("evidence_timestamps") or []
    if not isinstance(hallazgos, list):
        hallazgos = []
    segments = [hallazgo_to_segment(h, raw) for h in hallazgos if isinstance(h, dict)]
    inconsistencias = validate_response_coherence(raw, segments)
    informe = build_fenomeno_informe(segments, duration_s=duration_s, inconsistencias=inconsistencias)
    derived_fields = sorted(
        {
            f"{i}:{k}"
            for i, seg in enumerate(segments)
            for k, p in (seg.get("provenance") or {}).items()
            if p in {PROV_NARRATIVA, PROV_BOOL_GLOBAL, PROV_HALLAZGO}
        }
    )
    missing_fields = sorted(
        {
            f"{i}:{k}"
            for i, seg in enumerate(segments)
            for k in (seg.get("campos_no_recuperables") or [])
        }
    )
    return {
        "version_experimental": EXPERIMENTAL_VERSION_V211,
        "segmentos": segments,
        "n_segmentos": len(segments),
        "inconsistencias_modelo": inconsistencias,
        "informe_fenomenos": informe,
        "campos_derivados": derived_fields,
        "campos_no_recuperables": missing_fields,
        "globals_legacy": {
            "slideshow": raw.get("slideshow"),
            "usa_fotografias": raw.get("usa_fotografias"),
            "producto_se_mueve": raw.get("producto_se_mueve"),
            "persona_se_mueve": raw.get("persona_se_mueve"),
            "congelamientos_prolongados": raw.get("congelamientos_prolongados"),
            "zoom_artificial": raw.get("zoom_artificial"),
            "movimiento_real": raw.get("movimiento_real"),
            "presentacion_reloj": raw.get("presentacion_reloj"),
        },
        "nota": (
            "Esquema 2.1.1-exp. Segmentos individuales sustituyen el booleano global slideshow "
            "como categoría única. Campos derivados se marcan en provenance; no se inventan."
        ),
    }


def legacy_problematic_filter_count(hallazgos: list[dict]) -> int:
    """Replica el filtro roto de Fase 2 (2.1.0) para comparación antes/después."""
    keys = {
        "usa_fotografias",
        "fotos_pantalla_completa",
        "slideshow",
        "congelamientos_prolongados",
        "fondo_estatico",
        "loops",
        "imagenes_repetidas",
    }
    n = 0
    for h in hallazgos:
        if not isinstance(h, dict):
            continue
        car = str(h.get("caracteristica") or "")
        desc = str(h.get("descripcion_visual") or "")
        if car in keys or "foto" in car.lower() or "estatic" in desc.lower():
            n += 1
    return n
