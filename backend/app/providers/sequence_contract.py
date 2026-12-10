"""Contrato compartido OpenAI / Claude para investigación visual Marco 2.1 IA.

El prompt es ciego a carpetas TRUE/FALSE y a resultados de TikTok.
"""

from __future__ import annotations

import json
import re

BLIND_RESEARCH_PROMPT = """Eres un analista visual de secuencias de video de producto (reloj).
Recibes fotogramas JPEG ordenados con su marca de tiempo en segundos.

REGLAS OBLIGATORIAS:
- NO conoces si el video fue aprobado o penalizado.
- NO recibes etiqueta de carpeta (TRUE/FALSE) ni resultado de moderación.
- NO afirmes el algoritmo de TikTok ni digas que hay una infracción.
- Describe solo lo observable. Distingue hipótesis de hecho.
- Cada hallazgo debe citar timestamps en segundos.
- NO uses un solo booleano global para mezclar fotografía fija, diapositivas, freeze y plano quieto.
- NO confundas zoom, corte o cambio de encuadre con movimiento físico del reloj.
- Distingue: movimiento de cámara, del fondo, de la persona, del producto, e interacción persona-producto.

Devuelve ÚNICAMENTE un objeto JSON con estas claves:
presentacion_reloj (string breve: cómo se muestra el reloj),
persona_real (bool|null),
producto_fisico (bool|null),
persona_se_mueve (bool|null),
producto_se_mueve (bool|null),
movimiento_humano_nivel (string: ninguno|leve|medio|alto|null),
movimiento_producto_nivel (string: ninguno|leve|medio|alto|null),
movimiento_real (bool),
movimiento_artificial (bool),
solo_movimiento_camara (bool|null),
interaccion_persona_producto (bool|null),
fondo_estatico (bool),
fondo_cambia (bool),
tipo_transiciones (string: cortes|fundidos|zoom|ninguna|mixta|null),
usa_fotografias (bool|null),
slideshow (bool|null),
imagenes_repetidas (bool|null),
loops (bool|null),
congelamientos_prolongados (bool|null),
fotos_pantalla_completa (bool|null),
zoom_artificial (bool|null),
transiciones_simulan_movimiento (bool|null),
segmentos_fotografia_count (number|null),
duracion_estaticos_total_s (number|null),
tramo_quieto_max_s (number|null),
duracion_dinamica_s (number|null),
proporcion_dinamica (number|null),
caracteristicas_recurrentes (lista de strings),
confianza_global (0-1),
hallazgos: lista de segmentos {
  inicio, fin,
  tipo_visual: foto_estatica|video_real|video_congelado|zoom_sobre_foto|diapositiva|composicion_grafica|indeterminado,
  movimiento_camara: ninguno|leve|medio|alto|indeterminado,
  movimiento_persona: mismos valores,
  movimiento_producto: mismos valores,
  movimiento_fondo: mismos valores,
  interaccion_persona_producto: bool|null,
  evidencia_visual: string,
  confianza: 0-1,
  limitaciones: lista de strings,
  descripcion_visual: string (opcional, narrativa del segmento),
  caracteristica: string (opcional, etiqueta libre; NO sustituye tipo_visual)
}.
Compatibilidad: también se aceptan timestamp_inicio/timestamp_fin en lugar de inicio/fin.
Si no puedes ver algo, usa null o indeterminado. No inventes.
"""

SCHEMA_BOOL_KEYS = (
    "persona_real",
    "producto_fisico",
    "persona_se_mueve",
    "producto_se_mueve",
    "movimiento_real",
    "movimiento_artificial",
    "solo_movimiento_camara",
    "interaccion_persona_producto",
    "fondo_estatico",
    "fondo_cambia",
    "usa_fotografias",
    "slideshow",
    "imagenes_repetidas",
    "loops",
    "congelamientos_prolongados",
    "fotos_pantalla_completa",
    "zoom_artificial",
    "transiciones_simulan_movimiento",
)

COMPARE_FEATURE_KEYS = SCHEMA_BOOL_KEYS + (
    "movimiento_humano_nivel",
    "movimiento_producto_nivel",
)


def prompt_is_label_blind(text: str = BLIND_RESEARCH_PROMPT) -> bool:
    lower = text.lower()
    return (
        "no conoces si el video fue aprobado o penalizado" in lower
        and "true/false" in lower
        and "infracción" in lower
    )


def _strip_markdown_fence(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _repair_truncated_json(chunk: str) -> dict | None:
    """Intenta cerrar un JSON truncado por max_tokens. No inventa campos."""
    chunk = chunk.rstrip().rstrip(",")
    for end in range(len(chunk), max(0, len(chunk) - 1200), -1):
        candidate = chunk[:end].rstrip().rstrip(",")
        for closer in ("}", "]}", '"}', '"]}', '"}]}'):
            try:
                return json.loads(candidate + closer)
            except json.JSONDecodeError:
                continue
    return None


def _partial_bool_extract(text: str) -> dict:
    """Extrae booleanos literales del texto si el JSON completo no parsea."""
    keys = (
        "persona_real",
        "producto_fisico",
        "persona_se_mueve",
        "producto_se_mueve",
        "interaccion_persona_producto",
        "solo_movimiento_camara",
        "fondo_estatico",
        "fondo_cambia",
        "usa_fotografias",
        "slideshow",
        "imagenes_repetidas",
        "loops",
        "congelamientos_prolongados",
        "fotos_pantalla_completa",
        "zoom_artificial",
        "transiciones_simulan_movimiento",
        "movimiento_real",
        "movimiento_artificial",
    )
    out: dict = {"partial_extract": True, "repair_mode": "partial_bools"}
    found = False
    for key in keys:
        match = re.search(rf'"{key}"\s*:\s*(true|false|null)', text)
        if not match:
            continue
        found = True
        token = match.group(1)
        out[key] = None if token == "null" else token == "true"
    # Presentación / confianza si aparecen
    m_pres = re.search(r'"presentacion_reloj"\s*:\s*"((?:\\.|[^"\\])*)"', text)
    if m_pres:
        out["presentacion_reloj"] = m_pres.group(1)
        found = True
    m_conf = re.search(r'"confianza_global"\s*:\s*([0-9.]+)', text)
    if m_conf:
        try:
            out["confianza_global"] = float(m_conf.group(1))
            found = True
        except ValueError:
            pass
    return out if found else {}


def parse_json_object(text: str | None) -> dict:
    """Parsea JSON del modelo. Distingue parse_error; intenta reparar truncados.

    Guarda hasta 50k del texto crudo si falla (antes se cortaba a 2000 y se perdía evidencia).
    """
    if text is None:
        return {"parse_error": True, "texto": "", "repair_mode": "empty_content"}
    original = text
    text = _strip_markdown_fence(text)
    if not text.strip():
        return {"parse_error": True, "texto": "", "repair_mode": "empty_content"}
    try:
        payload = json.loads(text)
        if isinstance(payload, dict):
            payload.setdefault("repair_mode", "full")
            return payload
        return {"parse_error": True, "texto": original[:50000], "repair_mode": "non_object"}
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*", text, flags=re.DOTALL)
    if not match:
        return {"parse_error": True, "texto": original[:50000], "repair_mode": "no_brace"}
    chunk = match.group(0)
    # Intento con cierre natural si el JSON venía completo dentro del fence
    try:
        # greedy hasta el último }
        last = chunk.rfind("}")
        if last != -1:
            payload = json.loads(chunk[: last + 1])
            if isinstance(payload, dict):
                payload.setdefault("repair_mode", "brace_slice")
                return payload
    except json.JSONDecodeError:
        pass
    repaired = _repair_truncated_json(chunk)
    if repaired and isinstance(repaired, dict):
        repaired["repair_mode"] = "truncated_repair"
        return repaired
    partial = _partial_bool_extract(chunk)
    if partial:
        partial["parse_error"] = False
        return partial
    return {"parse_error": True, "texto": original[:50000], "repair_mode": "unrecoverable"}


def extract_openai_message_text(message: dict | None) -> str:
    """Extrae texto de message.content en formatos string / lista / output_text."""
    if not message:
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("type") in {"text", "output_text"} and item.get("text"):
                    parts.append(str(item["text"]))
                elif item.get("text"):
                    parts.append(str(item["text"]))
        return "\n".join(parts)
    for key in ("refusal", "output_text"):
        if message.get(key):
            return str(message[key])
    return ""


def estimate_usd_openai(prompt_tokens: int, completion_tokens: int, model: str) -> float:
    rates = {
        "gpt-4o-mini": (0.15, 0.60),
        "gpt-4o": (2.50, 10.0),
    }
    input_rate, output_rate = rates.get(model, (0.15, 0.60))
    return round((prompt_tokens / 1_000_000) * input_rate + (completion_tokens / 1_000_000) * output_rate, 6)


def estimate_usd_claude(input_tokens: int, output_tokens: int, model: str) -> float:
    # Orientativo; no es factura.
    rates = {
        "claude-sonnet-4-5": (3.0, 15.0),
        "claude-3-5-sonnet-latest": (3.0, 15.0),
        "claude-3-haiku-20240307": (0.25, 1.25),
    }
    input_rate, output_rate = rates.get(model, (3.0, 15.0))
    return round((input_tokens / 1_000_000) * input_rate + (output_tokens / 1_000_000) * output_rate, 6)
