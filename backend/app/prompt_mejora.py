"""Prompt de remake, armado solo con el informe. No llama a ningún modelo."""

from __future__ import annotations

import math
import re
import unicodedata

_SKIP_TYPES = {"presenter", "loop_revision"}
_OPTIONAL_TYPES = {"end_card", "frozen", "static", "loop", "zoom", "black"}
_STILL_TYPES = {"still_frame", "frozen", "static", "end_card", "black", "loop"}
_PHOTO_MOVE_TYPES = {"still_frame", "zoom", "slideshow", "aspect_change"}
_OFF_TYPES = {"qr_code", "offplatform_contact", "watermark"}
_AI_TYPES = {"ai_hint", "ai_label_text"}

_POLICY_BY_TYPE = {
    "still_frame": ("mx-estaticos", "mx-participacion"),
    "frozen": ("mx-estaticos",),
    "static": ("mx-estaticos",),
    "end_card": ("mx-estaticos",),
    "slideshow": ("mx-estaticos",),
    "zoom": ("mx-estaticos",),
    "black": ("mx-estaticos",),
    "loop": ("mx-estaticos",),
    "qr_code": ("mx-fuera-de-plataforma",),
    "offplatform_contact": ("mx-fuera-de-plataforma",),
    "watermark": ("mx-marca-de-agua",),
    "ai_hint": ("mx-ia",),
    "ai_label_text": ("mx-ia",),
    "claim_agua": ("mx-afirmaciones",),
    "claim_absoluto": ("mx-afirmaciones",),
    "claim_precio": ("mx-afirmaciones",),
    "claim_material": ("mx-afirmaciones",),
    "claim_garantia": ("mx-afirmaciones",),
    "claim_marca": ("mx-afirmaciones", "mx-falsificacion"),
    "product_mismatch": ("mx-producto",),
}

_NOUNS = {
    "reloj": "reloj",
    "relojes": "reloj",
    "watch": "reloj",
    "watches": "reloj",
    "pulsera": "pulsera",
    "collar": "collar",
    "bolsa": "bolsa",
    "lentes": "lentes",
    "audifonos": "audífonos",
}
_BRAND_STOP = {
    "mexico",
    "mas",
    "que",
    "parte",
    "para",
    "con",
    "del",
    "los",
    "las",
    "una",
    "uno",
    "the",
    "and",
    "shop",
    "tiktok",
    "video",
    "original",
    "autentico",
    "replica",
}


def _fold(text: str) -> str:
    stripped = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in stripped if unicodedata.category(char) != "Mn")


def format_time(seconds: float) -> str:
    """Mismo corte que el informe: minutos:segundos con un decimal."""
    value = max(0.0, float(seconds))
    minutes = int(value // 60)
    rest = value - minutes * 60
    whole = int(rest)
    tenth = int(math.floor((rest - whole) * 10 + 0.5))
    if tenth == 10:
        whole += 1
        tenth = 0
    if whole >= 60:
        minutes += whole // 60
        whole = whole % 60
    return f"{minutes}:{whole:02d}.{tenth}"


def _span(start: float, end: float) -> str:
    if abs(end - start) < 0.15:
        return f"En {format_time(start)}"
    return f"De {format_time(start)} a {format_time(end)}"


def _product_words(report: dict) -> tuple[str | None, str | None]:
    """Sustantivo y marca leídos en OCR o transcripción. No inventa texto."""
    audio = ((report.get("modules") or {}).get("audio") or {})
    chunks: list[str] = []
    for fragment in audio.get("ocr_fragments") or []:
        chunks.append(str(fragment.get("text") or ""))
    transcript = audio.get("transcript") or {}
    if transcript.get("text"):
        chunks.append(str(transcript.get("text") or ""))
    for segment in transcript.get("segments") or []:
        chunks.append(str(segment.get("text") or ""))
    nouns: list[str] = []
    brands: list[str] = []
    seen_brands: set[str] = set()
    for chunk in chunks:
        for token in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]+", chunk):
            folded = _fold(token)
            if folded in _NOUNS and _NOUNS[folded] not in nouns:
                nouns.append(_NOUNS[folded])
            if len(token) < 4 or token.upper() != token or folded in _BRAND_STOP or folded in _NOUNS:
                continue
            if folded in seen_brands:
                continue
            seen_brands.add(folded)
            brands.append(token)
    kept: list[str] = []
    for brand in brands:
        folded = _fold(brand)
        # CURRENT es un error de lectura de CURREN: quédate con la forma más corta ya leída.
        if any(
            other != brand and len(other) < len(brand) and _fold(other) in folded
            for other in brands
        ):
            continue
        kept.append(brand)
    noun = nouns[0] if nouns else None
    brand = kept[0] if kept else None
    return noun, brand


def _product_line(noun: str | None, brand: str | None) -> str | None:
    if noun and brand:
        shown = f"{noun} {brand}"
    elif brand:
        shown = brand
    elif noun:
        shown = noun
    else:
        return None
    return (
        f"En pantalla se leyó: {shown}. "
        "Úsalo solo como contexto del producto. No inventes medidas, materiales ni resistencia al agua."
    )


def _product_mismatch_action(finding: dict, name: str) -> str:
    metrics = finding.get("metrics") or {}
    differences = [str(part).strip() for part in (metrics.get("differences") or []) if str(part).strip()]
    reason = str(finding.get("reason") or "")
    recommendation = str(finding.get("recommendation") or "")
    blob = " ".join(differences + [reason, recommendation]).casefold()
    detail = ", ".join(differences)
    text = (
        f"corta o rehaz este tramo para que el {name} se vea igual que en las fotos de la ficha"
    )
    if detail:
        text += f". En la ficha se ve: {detail}"
    else:
        text += ": mismo diseño visible, mismos detalles, mismos colores y la misma variante"
    if differences:
        text += ". Copia de la ficha exactamente esos detalles visibles"
    elif "esfera" in blob or "dial" in blob:
        text += ". Copia el diseño de la esfera tal como aparece en la foto de esa variante"
    if "esfera" in blob or "dial" in blob or "logotipo" in blob:
        text += (
            ". Corta ese tramo o regenera un plano continuo en el que la esfera "
            "quede idéntica a la foto del SKU, con el logotipo legible y los números en su sitio"
        )
    return text


def _action(finding: dict, noun: str | None) -> str:
    kind = str(finding.get("type") or "")
    name = noun or "producto"
    actions = {
        "still_frame": (
            f"regraba el plano: una mano tiene que mover el {name} de verdad, en un plano continuo. "
            "Un zoom, un paneo o un temblor sobre una foto no cuenta"
        ),
        "end_card": f"reemplaza la pantalla final fija por un cierre con la mano girando el {name}",
        "frozen": f"regraba este tramo con la mano moviendo el {name}. No alargues una foto",
        "static": f"añade un gesto real de la mano sobre el {name}. Un temblor mínimo sigue viéndose como foto",
        "zoom": f"quita el zoom sobre la foto y graba la mano moviendo el {name}",
        "slideshow": f"no uses diapositivas. Graba un plano continuo en el que la mano mueva el {name}",
        "black": f"quita la pantalla negra y pon un plano del {name} en movimiento",
        "loop": "cambia el plano que se repite. No uses un bucle corto para simular movimiento",
        "aspect_change": "evita un recorte o un acercamiento: el fondo no puede quedarse quieto mientras solo se mueve el centro",
        "qr_code": "quita el código QR. El enlace tiene que quedarse dentro de TikTok Shop",
        "offplatform_contact": "quita el teléfono, el usuario o el enlace que saca al usuario de TikTok Shop",
        "watermark": "quita la marca de agua o el logotipo de otra plataforma",
        "typo": "corrige el texto mal escrito. No agregues una especificación que no esté en la ficha",
        "claim_agua": "quita la frase de resistencia al agua, o déjala solo si la ficha la respalda",
        "claim_absoluto": "quita el absoluto (el más barato, el mejor, NO.1) si no tiene respaldo",
        "claim_precio": "quita el precio o el descuento si no es el de la ficha",
        "claim_marca": "no presentes el producto como réplica, clon o imitación de una marca de lujo",
        "claim_material": "contrasta el material con la ficha y quítalo si no puedes respaldarlo",
        "claim_garantia": "contrasta la garantía con la ficha y quítala si no puedes respaldarla",
        "ai_label_text": "deja visible la etiqueta de contenido generado por IA",
        "product_mismatch": _product_mismatch_action(finding, name),
    }
    if kind in actions:
        return actions[kind]
    recommendation = str(finding.get("recommendation") or "").strip()
    sentence = recommendation.split(". ")[0].strip().rstrip(".")
    if sentence and not re.search(r"\b(MAD|HSV|px/s|homograf)", sentence, re.I):
        return sentence[0].lower() + sentence[1:] if sentence else sentence
    title = str(finding.get("title") or "este tramo").strip().rstrip(".")
    return f"corrige «{title[0].lower() + title[1:] if title else 'este tramo'}»"


def _actionable(findings: list[dict]) -> list[dict]:
    chosen = []
    for finding in findings:
        if finding.get("type") in _SKIP_TYPES or finding.get("type") == "ai_hint":
            continue
        if finding.get("module") == "ai" and finding.get("type") != "ai_label_text":
            continue
        if finding.get("severity") not in {"alto", "revisar"}:
            continue
        if finding.get("cuenta_en_riesgo") is False:
            continue
        chosen.append(finding)
    chosen.sort(key=lambda item: (float(item.get("start_s") or 0), float(item.get("end_s") or 0), str(item.get("type"))))
    return chosen


def _optional(findings: list[dict], actionable_ids: set[str]) -> list[dict]:
    chosen = []
    for finding in findings:
        if finding.get("id") in actionable_ids or finding.get("type") not in _OPTIONAL_TYPES:
            continue
        if finding.get("severity") == "info" or finding.get("cuenta_en_riesgo") is False:
            chosen.append(finding)
    chosen.sort(key=lambda item: (float(item.get("start_s") or 0), float(item.get("end_s") or 0)))
    return chosen


def _duration(report: dict, findings: list[dict]) -> float:
    meta = report.get("metadata") or {}
    duration = float(meta.get("duration_s") or 0)
    if duration > 0:
        return duration
    ends = [float(item.get("end_s") or 0) for item in findings]
    return max(ends, default=0.0)


def _merged(findings: list[dict]) -> list[tuple[float, float]]:
    spans = []
    for finding in findings:
        start = max(0.0, float(finding.get("start_s") or 0))
        end = max(start, float(finding.get("end_s") or start))
        # Un hallazgo puntual (inicio = fin) ocupa un instante; si no se ensancha,
        # «Qué conservar» puede decir que ese segundo no tiene hallazgos.
        if end - start < 0.15:
            end = start + 0.5
        spans.append((start, end))
    spans.sort()
    merged: list[tuple[float, float]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1] + 0.35:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _keeps(merged: list[tuple[float, float]], duration: float) -> list[tuple[float, float]]:
    if duration <= 0:
        return []
    cursor = 0.0
    keeps: list[tuple[float, float]] = []
    for start, end in merged:
        if start - cursor >= 0.45:
            keeps.append((cursor, min(start, duration)))
        cursor = max(cursor, end)
    if duration - cursor >= 0.45:
        keeps.append((cursor, duration))
    return keeps


def _requirements(findings: list[dict], policies: list[dict]) -> list[str]:
    types = {str(item.get("type") or "") for item in findings}
    lines = [
        "Una persona o una mano mueve el producto de verdad, en un plano continuo.",
        "El producto se ve igual que en la ficha.",
        "Si usas inteligencia artificial, etiquétala como contenido generado.",
    ]
    if types & _PHOTO_MOVE_TYPES:
        lines.append("Sin zoom ni paneo sobre una foto.")
    if "slideshow" in types:
        lines.append("Sin diapositivas.")
    if types & _STILL_TYPES:
        lines.append("Sin pantallas fijas de más de cerca de 1 segundo.")
    if types & _OFF_TYPES:
        lines.append("Sin códigos QR, teléfonos, usuarios, enlaces ni marcas de agua de otra plataforma.")
    if any(kind.startswith("claim_") for kind in types):
        lines.append("Sin afirmaciones absolutas ni de resistencia al agua, salvo que la ficha las respalde.")
    if "product_mismatch" in types:
        lines.append(
            "El producto del video tiene que coincidir con las fotos de la ficha, "
            "incluido el diseño visible de la esfera si es un reloj."
        )
    wanted: list[str] = []
    for kind in types:
        for policy_id in _POLICY_BY_TYPE.get(kind, ()):
            if policy_id not in wanted:
                wanted.append(policy_id)
    by_id = {item.get("id"): item for item in policies}
    for policy_id in wanted:
        rule = by_id.get(policy_id)
        if not rule or rule.get("market") != "MX":
            continue
        if not rule.get("related_evidence"):
            continue
        title = str(rule.get("title") or "").strip()
        if title:
            lines.append(f"Regla de México que aplica: {title}.")
    return lines


def _change_lines(findings: list[dict], noun: str | None, prefix: str = "") -> list[str]:
    lines = []
    seen: set[tuple[str, str]] = set()
    for finding in findings:
        start = float(finding.get("start_s") or 0)
        end = float(finding.get("end_s") or start)
        action = _action(finding, noun)
        key = (_span(start, end), action)
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"{_span(start, end)}: {prefix}{action}.")
    return lines


def build_improvement_prompt(report: dict) -> str:
    findings = list(report.get("findings") or [])
    noun, brand = _product_words(report)
    actionable = _actionable(findings)
    actionable_ids = {str(item.get("id")) for item in actionable}
    optional = _optional(findings, actionable_ids) if not actionable else []
    duration = _duration(report, findings)
    can_stay = not actionable

    objetivo = (
        "Video de producto para TikTok Shop México que cumpla las reglas de la tienda. "
        "Rehaz solo lo que se indica. No inventes especificaciones del producto."
    )
    if can_stay:
        objetivo += " El video puede quedarse como está."

    if can_stay:
        keep_lines = [
            f"De {format_time(0)} a {format_time(duration)}: consérvalo. No hay un hallazgo que obligue a cambiarlo."
        ] if duration > 0 else ["Consérvalo. No hay un hallazgo que obligue a cambiarlo."]
    else:
        keeps = _keeps(_merged(actionable), duration)
        if keeps:
            keep_lines = [
                f"De {format_time(start)} a {format_time(end)}: consérvalo. Este tramo no tiene hallazgos."
                for start, end in keeps
            ]
        else:
            keep_lines = ["No hay un tramo sin hallazgos. Hay que rehacer el plano."]

    if actionable:
        change_lines = _change_lines(actionable, noun)
    else:
        change_lines = ["No hay cambios obligatorios."]
        optional_lines = _change_lines(optional, noun, prefix="si quieres pulirlo, ")
        if not optional_lines:
            optional_lines = [
                "Si quieres pulirlo, deja la mano sobre el producto hasta el final y no agregues una tarjeta fija."
            ]
        change_lines.append("Mejoras opcionales:")
        change_lines.extend(f"- {line}" for line in optional_lines)

    requirements = _requirements(actionable, list(report.get("policies") or []))
    duration_lines = [f"Conserva la duración original: {duration:.1f} segundos."]
    product_line = _product_line(noun, brand)
    if product_line:
        duration_lines.append(product_line)

    blocks = [
        "1. Objetivo",
        objetivo,
        "",
        "2. Qué conservar",
        *[f"- {line}" if not line.startswith("No hay un tramo") else line for line in keep_lines],
        "",
        "3. Cambios por tramo",
        *([f"- {line}" for line in change_lines] if actionable else change_lines[:1] + [""] + change_lines[1:]),
        "",
        "4. Requisitos generales",
        *[f"- {line}" for line in requirements],
        "",
        "5. Duración",
        *[f"- {line}" for line in duration_lines],
    ]
    return "\n".join(blocks).rstrip() + "\n"


def attach_prompt(report: dict) -> dict:
    """Devuelve el informe con prompt_mejora. No toca el puntaje."""
    if not report or report.get("prompt_mejora"):
        return report
    updated = dict(report)
    updated["prompt_mejora"] = build_improvement_prompt(report)
    return updated
