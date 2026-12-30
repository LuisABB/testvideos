"""Prompt de generación, armado solo con el informe. No llama a ningún modelo.

El texto que se pega en Dreamina o Seedance va en inglés. El informe, el
análisis y los avisos siguen en español.
"""

from __future__ import annotations

import math
import re
import unicodedata

_OFF_TYPES = {"qr_code", "offplatform_contact", "watermark"}

_NOUNS = {
    "reloj": "watch",
    "relojes": "watch",
    "watch": "watch",
    "watches": "watch",
    "pulsera": "bracelet",
    "collar": "necklace",
    "bolsa": "bag",
    "lentes": "glasses",
    "audifonos": "headphones",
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

_GENERIC_LABELS = {
    "",
    "foto de referencia",
    "foto de la ficha",
    "fotos de referencia",
    "cuadro del video",
    "la variante de la ficha",
    "reloj",
    "el producto",
    "producto",
}

_PLACEHOLDER_RE = re.compile(
    r"(?i)color of that variant|del color de esa variante|esfera del color de la foto|"
    r"como en la foto del sku|caja y correa del color"
)

_EDIT_LANGUAGE = re.compile(
    r"(?i)qu[eé] conservar|cons[eé]rvalo|conserva la duraci[oó]n|"
    r"corta o rehaz|corta ese tramo|corta el tramo|rehaz este tramo|"
    r"cambios por tramo|el video puede quedarse|"
    r"\bkeep (?:this|the) (?:clip|shot|stretch|segment)|"
    r"\bcut (?:this|the) (?:clip|shot|stretch|segment)|"
    r"\btrim (?:this|the)|leave the rest|do not regenerate|"
    r"edit the existing video|keep the original duration"
)

_SPANISH_MARKERS = re.compile(
    r"(?i)\b(variantes|escena|secuencia de tomas|requisitos|estilo|evitar|"
    r"notas del informe|el reloj|la mano|en la ficha|en el video|"
    r"plano continuo|primer plano|sin tarjeta|logotipo|agujas|"
    r"caja plateada|esfera negra|segundos)\b"
)
_ENGLISH_MARKERS = re.compile(
    r"(?i)\b(variants|scene|shot sequence|requirements|style|avoid|"
    r"the watch|the hand|listing|continuous shot|close-up|logo|"
    r"dial|bracelet|seconds|identical)\b"
)

# Orden de la ficha CURREN 8321 en TikTok Shop, si el video no da otro orden.
_LISTING_ORDER = ("azul", "dorado", "negro", "plateado", "plateado negro", "plata")

_VARIANT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"plateado[\s_-]*negro|plata[\s_-]*negra|silver(?:\s+with)?\s+black|black\s+dial", re.I), "plateado negro"),
    (re.compile(r"plateado(?:\s+con)?\s+esfera\s+negra|plata(?:\s+con)?\s+esfera\s+negra", re.I), "plateado negro"),
    (re.compile(r"plateado(?:\s+con)?\s+esfera\s+(?:clara|blanca)|plata(?:\s+esfera\s+blanca)?|silver(?:\s+with)?\s+(?:white|light)", re.I), "plateado"),
    (re.compile(r"\bdorado\b|\boro\b|\bgold\b", re.I), "dorado"),
    (re.compile(r"\bazul\b|\bblue\b", re.I), "azul"),
    (re.compile(r"\bnegro\b|\bblack\b", re.I), "negro"),
    (re.compile(r"\bplateado\b|\bplata\b|\bsilver\b", re.I), "plateado"),
]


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


def _span_en(start: float, end: float) -> str:
    if abs(end - start) < 0.15:
        return f"at {format_time(start)}"
    return f"from {format_time(start)} to {format_time(end)}"


def _product_words(report: dict) -> tuple[str | None, str | None]:
    """Sustantivo y marca leídos en OCR, transcripción, URL o hallazgos."""
    audio = ((report.get("modules") or {}).get("audio") or {})
    chunks: list[str] = []
    for fragment in audio.get("ocr_fragments") or []:
        chunks.append(str(fragment.get("text") or ""))
    transcript = audio.get("transcript") or {}
    if transcript.get("text"):
        chunks.append(str(transcript.get("text") or ""))
    for segment in transcript.get("segments") or []:
        chunks.append(str(segment.get("text") or ""))
    product = ((report.get("modules") or {}).get("product") or {})
    comparison = product.get("comparison") or {}
    chunks.append(str(comparison.get("product_url") or ""))
    chunks.append(str(report.get("filename") or ""))
    chunks.append(str(report.get("prompt_entrada") or ""))
    for finding in report.get("findings") or []:
        chunks.append(str(finding.get("reason") or ""))
        chunks.append(str(finding.get("title") or ""))
    nouns: list[str] = []
    brands: list[str] = []
    seen_brands: set[str] = set()
    blob = " ".join(chunks)
    if re.search(r"\bcurren\b", blob, re.I):
        brands.append("CURREN")
        seen_brands.add("curren")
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
        if any(
            other != brand and len(other) < len(brand) and _fold(other) in folded
            for other in brands
        ):
            continue
        kept.append(brand)
    noun = nouns[0] if nouns else "watch"
    brand = kept[0] if kept else None
    if brand:
        brand = brand.upper() if brand.isalpha() else brand
    return noun, brand


def split_mismatch(finding: dict) -> tuple[str, str]:
    """Separa los defectos del video del diseño correcto de la ficha."""
    metrics = finding.get("metrics") or {}
    differences = [str(part).strip() for part in (metrics.get("differences") or []) if str(part).strip()]
    reason = str(finding.get("reason") or "").strip()
    video = ", ".join(differences) if differences else (reason or "el diseño no coincide")
    listing_bits = []
    blob = " ".join(differences + [reason]).casefold()
    if "12/3/6/9" in blob or "número" in blob or "numero" in blob:
        listing_bits.append("números 12/3/6/9 en su sitio")
    if "índice" in blob or "indice" in blob:
        listing_bits.append("índices finos como en la foto de la ficha")
    if "logotipo" in blob or "logo" in blob:
        listing_bits.append("logotipo legible y alineado con el eje 12-6")
    if "esfera" in blob or "dial" in blob or not listing_bits:
        listing_bits.append("el diseño de la esfera igual a la foto de esa variante")
    listing = ", ".join(dict.fromkeys(listing_bits))
    return video, listing


def contains_edit_language(text: str) -> bool:
    return bool(_EDIT_LANGUAGE.search(text or ""))


def variants_block_first(text: str, *, allow_legacy: bool = False) -> bool:
    stripped = (text or "").lstrip()
    if stripped.startswith("Variants:"):
        return True
    return bool(allow_legacy and stripped.startswith("Variantes:"))


def mostly_spanish(text: str) -> bool:
    blob = text or ""
    if "Variantes:" in blob and "Variants:" not in blob:
        return True
    body = blob.split("Report notes:")[0]
    spanish = len(_SPANISH_MARKERS.findall(body))
    english = len(_ENGLISH_MARKERS.findall(body))
    if spanish >= 6 and spanish > english:
        return True
    return False


def contains_placeholder_design(text: str) -> bool:
    return bool(_PLACEHOLDER_RE.search(text or ""))


def contains_asset_reference(text: str) -> bool:
    from app.variant_describe import looks_like_asset_token

    return looks_like_asset_token(text or "")


def shots_use_variant_variables(text: str) -> bool:
    blob = text or ""
    if "Shot sequence:" not in blob:
        return False
    shots = blob.split("Shot sequence:", 1)[1]
    shots = shots.split("Requirements:", 1)[0]
    lines = [line.strip() for line in shots.splitlines() if line.strip().startswith("From ")]
    if not lines:
        return False
    return all(re.search(r"Variant \d+ \(", line) or "listing watch" in line for line in lines)


def _canonical_variant(label: str) -> str | None:
    from app.variant_describe import is_listing_variant_label

    folded = _fold(label or "")
    if not folded or folded in _GENERIC_LABELS:
        return None
    if not is_listing_variant_label(label):
        return None
    for pattern, key in _VARIANT_PATTERNS:
        if pattern.search(label or "") or pattern.search(folded):
            return key
    cleaned = re.sub(r"\s+", " ", (label or "").strip())
    if cleaned.casefold() in _GENERIC_LABELS:
        return None
    return cleaned


def _english_variant_name(key: str) -> str:
    mapping = {
        "azul": "Blue",
        "dorado": "Gold",
        "negro": "Black",
        "plateado": "Silver",
        "plata": "Silver",
        "plateado negro": "Silver with black dial",
    }
    return mapping.get(key, key[:1].upper() + key[1:] if key else "Listing variant")


def _listing_name(key: str) -> str:
    mapping = {
        "azul": "azul",
        "dorado": "dorado",
        "negro": "negro",
        "plateado": "plateado",
        "plata": "plateado",
        "plateado negro": "plateado negro",
    }
    return mapping.get(key, key)


def _add_variant(names: list[str], label: str) -> None:
    key = _canonical_variant(label)
    if not key:
        return
    if key not in names:
        names.append(key)


def _variant_keys(report: dict) -> list[str]:
    names: list[str] = []
    comparison = (((report.get("modules") or {}).get("product") or {}).get("comparison") or {})
    timeline = list(comparison.get("variant_timeline") or [])
    timeline.sort(key=lambda item: float(item.get("t") or 0))
    for item in timeline:
        _add_variant(names, str(item.get("variant") or item.get("label") or ""))
    pairs = list(comparison.get("pairs") or [])
    pairs.sort(key=lambda item: float(item.get("t") or 0))
    for pair in pairs:
        _add_variant(names, str(pair.get("variant") or pair.get("reference_label") or ""))
        for extra in pair.get("matching_reference_labels") or []:
            _add_variant(names, str(extra))
    judges = comparison.get("judges") or {}
    payload_pairings = []
    vision_payload = ((comparison.get("vision") or {}).get("payload") or {})
    payload_pairings.extend(vision_payload.get("pairings") or [])
    product_payload = ((report.get("modules") or {}).get("product") or {}).get("payload") or {}
    payload_pairings.extend(product_payload.get("pairings") or [])
    for pairing in payload_pairings:
        _add_variant(names, str(pairing.get("variant") or ""))
    for ref in comparison.get("references") or []:
        _add_variant(names, str(ref.get("label") or ""))
    for finding in report.get("findings") or []:
        if finding.get("type") != "product_mismatch":
            continue
        metrics = finding.get("metrics") or {}
        _add_variant(names, str(metrics.get("variant") or ""))
        reason = str(finding.get("reason") or "")
        for pattern, key in _VARIANT_PATTERNS:
            if pattern.search(reason) and key not in names:
                names.append(key)
                break
    original = str(report.get("prompt_entrada") or "")
    if original:
        for pattern, key in _VARIANT_PATTERNS:
            if pattern.search(original) and key not in names:
                names.append(key)
    listing_rank = {name: index for index, name in enumerate(_LISTING_ORDER)}
    if not timeline and not pairs:
        names.sort(key=lambda item: listing_rank.get(item, 50))
    return names


def _vision_dial_bits(report: dict, variant_key: str) -> list[str]:
    bits: list[str] = []
    comparison = (((report.get("modules") or {}).get("product") or {}).get("comparison") or {})
    blobs: list[str] = []
    for finding in report.get("findings") or []:
        if finding.get("type") != "product_mismatch":
            continue
        reason = str(finding.get("reason") or "")
        metrics_variant = str((finding.get("metrics") or {}).get("variant") or "")
        found = _canonical_variant(metrics_variant) or _canonical_variant(reason)
        if found not in {None, variant_key}:
            continue
        blobs.append(reason)
        blobs.extend(str(part) for part in ((finding.get("metrics") or {}).get("differences") or []))
    judges = comparison.get("judges") or {}
    for role in ("primary", "secondary"):
        block = judges.get(role) or {}
        for item in block.get("mismatches") or []:
            variant = str(item.get("variant") or "")
            if _canonical_variant(variant) not in {None, variant_key}:
                continue
            blobs.append(str(item.get("reason_es") or ""))
            blobs.extend(str(part) for part in (item.get("differences") or []))
            letters = str(item.get("logo_letters") or "").strip()
            if letters:
                blobs.append(letters)
    text = " ".join(blobs).casefold()
    if "12/3/6/9" in text or "número" in text or "numero" in text or "numeral" in text:
        bits.append("numerals 12/3/6/9 in place")
    if "índice" in text or "indice" in text or "index" in text or "tick" in text:
        bits.append("thin stick indices")
    if "logotipo" in text or "logo" in text:
        bits.append("logo readable and aligned with the 12-6 axis")
    return list(dict.fromkeys(bits))


def _default_dial_bits(brand: str | None) -> list[str]:
    logo = brand or "CURREN"
    return [
        "numerals 12/3/6/9",
        "thin stick indices",
        f"red-box {logo} logo horizontal below 12",
        "hands in place",
    ]


def _description_for(report: dict, key: str) -> dict:
    comparison = (((report.get("modules") or {}).get("product") or {}).get("comparison") or {})
    stored = comparison.get("variant_descriptions") or report.get("variant_descriptions") or {}
    listing = _listing_name(key)
    for candidate in (key, listing, _english_variant_name(key)):
        item = stored.get(candidate) or stored.get(str(candidate).casefold())
        if isinstance(item, dict):
            return item
    for label, item in stored.items():
        if _canonical_variant(str(label)) == key and isinstance(item, dict):
            return item
    return {}


def _field(description: dict, key: str) -> str:
    return str(description.get(key) or "").strip()


def _variant_design(report: dict, key: str) -> str:
    english = _english_variant_name(key)
    listing = _listing_name(key)
    _noun, brand = _product_words(report)
    brand_name = brand or "CURREN"
    description = _description_for(report, key)
    case = _field(description, "case_color")
    bracelet = _field(description, "bracelet_color")
    dial = _field(description, "dial_color")
    indices = _field(description, "indices") or "thin stick indices"
    hands = _field(description, "hands") or "hands visible"
    numerals = _field(description, "numerals") or "12/3/6/9"
    logo_text = _field(description, "logo_text") or brand_name
    logo_position = _field(description, "logo_position") or "below 12"
    logo_orientation = _field(description, "logo_orientation") or "horizontal"
    parts = []
    if case:
        parts.append(f"{case} case")
    if bracelet:
        parts.append(f"{bracelet} bracelet")
    if dial:
        parts.append(f"{dial} dial")
    parts.append(indices)
    parts.append(hands)
    parts.append(f"numerals {numerals}")
    parts.append(f"{logo_text} logo {logo_orientation} {logo_position}")
    subdials = _field(description, "subdials")
    finish = _field(description, "finish")
    if subdials:
        parts.append(f"subdials {subdials}")
    if finish:
        parts.append(f"finish {finish}")
    for key, prefix in (
        ("case_diameter_rel", "case diameter"),
        ("case_thickness", "case thickness"),
        ("bracelet_width_rel", "bracelet width"),
        ("dial_to_case", "dial-to-case"),
        ("size_vs_hand", "size vs hand"),
    ):
        value = _field(description, key)
        if value:
            parts.append(f"{prefix} {value}")
    return f"{english} ({listing}): " + ", ".join(parts) + "."


def variant_ref(index: int, key: str) -> str:
    return f"Variant {index} ({_english_variant_name(key)})"


def variants_block(report: dict) -> str:
    lines = ["Variants:"]
    keys = _variant_keys(report)
    if not keys:
        _noun, brand = _product_words(report)
        brand_bit = f" Brand spelled exactly {brand}." if brand else ""
        lines.append(f"1) Listing watch: use only the listing photos.{brand_bit}")
        return "\n".join(lines)
    for index, key in enumerate(keys, start=1):
        lines.append(f"{index}) {_variant_design(report, key)}")
    _noun, brand = _product_words(report)
    if brand:
        lines.append(f"Brand spelled exactly {brand} on every variant.")
    return "\n".join(lines)


def _duration(report: dict, findings: list[dict]) -> float:
    meta = report.get("metadata") or {}
    duration = float(meta.get("duration_s") or 0)
    if duration > 0:
        return duration
    ends = [float(item.get("end_s") or 0) for item in findings]
    return max(ends, default=0.0)


def _original_intent(original: str) -> dict:
    blob = original or ""
    folded = _fold(blob)
    group = bool(re.search(r"grupo|group|fila|cinco|5 reloj|five watch|all variants|todas las variantes", folded))
    lift = bool(re.search(r"alza|levanta|lift|picks? up|toma uno|sostiene", folded))
    closeup = bool(re.search(r"primer plano|close-?up|esfera|dial", folded))
    return {"group": group or not blob, "lift": lift or not blob, "closeup": closeup or not blob, "raw": blob}


def _shot_sequence(report: dict, duration: float, original: str) -> list[str]:
    keys = _variant_keys(report)
    intent = _original_intent(original)
    comparison = (((report.get("modules") or {}).get("product") or {}).get("comparison") or {})
    timeline = list(comparison.get("variant_timeline") or [])
    lines = ["Shot sequence:"]
    if intent["group"] and len(keys) > 1:
        group_end = round(min(duration * 0.28, max(2.0, duration * 0.22)), 1)
        shown = ", ".join(variant_ref(index, key) for index, key in enumerate(keys, start=1))
        lines.append(
            f"From {format_time(0)} to {format_time(group_end)}: continuous group shot. "
            f"On screen: {shown}. A real hand enters and moves across the group. "
            "Each watch stays identical to its Variants entry."
        )
        cursor = group_end
    else:
        cursor = 0.0
    remaining = max(0.8, duration - cursor)
    close_keys = keys or []
    slot = remaining / (max(1, len(close_keys)) + 1)
    for index, key in enumerate(close_keys, start=1):
        start = cursor
        end = min(duration, cursor + slot)
        action = "lifts this watch" if intent["lift"] else "holds and turns this watch"
        lines.append(
            f"From {format_time(start)} to {format_time(end)}: continuous close-up. "
            f"On screen: {variant_ref(index, key)}. "
            f"The hand {action}. Design stays identical to that Variants entry. No morphing."
        )
        cursor = end
    last = variant_ref(len(close_keys), close_keys[-1]) if close_keys else "the listing watch"
    lines.append(
        f"From {format_time(cursor)} to {format_time(duration)}: closing continuous shot. "
        f"On screen: {last}. The hand keeps turning that watch through the final frame. No static end card."
    )
    if original.strip():
        lines.append("Keep the original product story and hand action as a complete new prompt.")
    return lines


def _english_note_text(text: str) -> str:
    replacements = (
        ("faltan los números 12/3/6/9", "the 12/3/6/9 numerals are missing"),
        ("los índices son barras gruesas y no las marcas finas de la ficha", "the indices are thick bars, not the thin listing marks"),
        ("el logotipo está deformado", "the logo is warped"),
        ("números 12/3/6/9 en su sitio", "numerals 12/3/6/9 in place"),
        ("índices finos como en la foto de la ficha", "thin indices as in the listing photo"),
        ("logotipo legible y alineado con el eje 12-6", "readable logo aligned with the 12-6 axis"),
        ("el diseño de la esfera igual a la foto de esa variante", "dial design identical to that variant listing photo"),
        ("el diseño no coincide", "the design does not match"),
    )
    value = text or ""
    for source, target in replacements:
        value = value.replace(source, target)
    return value


def _merged_mismatch_notes(findings: list[dict], report: dict | None = None) -> list[str]:
    rows = []
    for finding in findings:
        if finding.get("type") != "product_mismatch":
            continue
        start = float(finding.get("start_s") or 0)
        end = float(finding.get("end_s") or start)
        video, listing = split_mismatch(finding)
        metrics = finding.get("metrics") or {}
        variant = _canonical_variant(str(metrics.get("variant") or ""))
        if not variant:
            reason = str(finding.get("reason") or "")
            for pattern, key in _VARIANT_PATTERNS:
                if pattern.search(reason):
                    variant = key
                    break
        variant = variant or "listing"
        rows.append({"start": start, "end": end, "variant": variant, "video": video, "listing": listing})
    rows.sort(key=lambda item: (item["variant"], item["start"], item["end"]))
    merged: list[dict] = []
    for row in rows:
        if (
            merged
            and merged[-1]["variant"] == row["variant"]
            and row["start"] <= merged[-1]["end"] + 0.45
        ):
            merged[-1]["end"] = max(merged[-1]["end"], row["end"])
            if row["video"] not in merged[-1]["video"]:
                merged[-1]["video"] = merged[-1]["video"] + "; " + row["video"]
            continue
        merged.append(dict(row))
    merged.sort(key=lambda item: item["start"])
    notes = []
    for row in merged:
        keys = _variant_keys(report or {"findings": findings, "modules": {}})
        index = keys.index(row["variant"]) + 1 if row["variant"] in keys else 1
        label = variant_ref(index, row["variant"]) if row["variant"] != "listing" else "the listing watch"
        notes.append(
            f"In the video {_span_en(row['start'], row['end'])} ({label}): {_english_note_text(row['video'])}. "
            f"On the listing: {_english_note_text(row['listing'])}."
        )
    return notes


def build_improvement_prompt(report: dict, original_prompt: str | None = None) -> str:
    """Prompt completo en inglés para generar el video otra vez."""
    findings = list(report.get("findings") or [])
    duration = _duration(report, findings)
    if duration <= 0:
        duration = 15.0
    noun, brand = _product_words(report)
    original = (original_prompt if original_prompt is not None else report.get("prompt_entrada") or "") or ""
    keys = _variant_keys(report)
    shown = ", ".join(variant_ref(index, key) for index, key in enumerate(keys, start=1)) or "the listing watch"
    requirements = [
        "A real hand moves the product in a continuous shot.",
        f"Each watch on screen matches its Variants entry: {shown}.",
        "The product is identical to the listing in every frame.",
        "No morphing of the dial, logo, numerals, indices or hands.",
        "No static end card.",
        "If the video is AI-generated, label it as AI content on TikTok.",
        "Do not invent measurements, materials, water resistance or price.",
        "Refer to each watch only as Variant N (name) from the Variants block.",
    ]
    types = {str(item.get("type") or "") for item in findings}
    if types & _OFF_TYPES:
        requirements.append("No QR codes, phone numbers, usernames, links or other-platform watermarks.")
    if any(kind.startswith("claim_") for kind in types):
        requirements.append("No water-resistance or absolute claims unless the listing supports them.")
    avoid = [
        "unreadable, misspelled or rotated logo",
        "numerals or indices different from the listing",
        "dial design changing between shots",
        "static final frame",
    ]
    blocks = [
        variants_block(report),
        "",
        "Scene:",
        (
            f"Product video for TikTok Shop Mexico, {duration:.1f} seconds, generated complete from scratch. "
            f"A person presents {shown} with a real hand. Do not invent specifications."
        ),
        "",
        *_shot_sequence(report, duration, original),
        "",
        "Requirements:",
        *[f"- {line}" for line in requirements],
        "",
        "Style:",
        "Clear product light, simple background, real hand motion. The product does not change design.",
        "",
        "Avoid: " + "; ".join(avoid) + f"; mixing the design of one Variants entry with another ({shown}).",
    ]
    notes = _merged_mismatch_notes(findings, report)
    if notes:
        blocks.extend(["", "Report notes:", *[f"- {line}" for line in notes[:6]]])
    text = "\n".join(blocks).rstrip() + "\n"
    if len(text) > 4000:
        if "\nReport notes:" in text:
            text = text.split("\nReport notes:")[0].rstrip() + "\n"
        if len(text) > 4000:
            text = text[:3990].rstrip() + "\n"
    return text


def repair_generation_prompt(text: str, report: dict) -> str:
    """Quita instrucciones de edición y pone el bloque Variants al inicio."""
    kept = []
    for line in (text or "").splitlines():
        if contains_edit_language(line):
            continue
        kept.append(line)
    cleaned = "\n".join(kept).strip()
    if (
        not variants_block_first(cleaned)
        or mostly_spanish(cleaned)
        or contains_placeholder_design(cleaned)
        or contains_asset_reference(cleaned)
        or not shots_use_variant_variables(cleaned)
    ):
        cleaned = build_improvement_prompt(report)
    if len(cleaned) > 4000:
        cleaned = cleaned[:4000].rstrip()
    return cleaned


def attach_prompt(report: dict) -> dict:
    """Devuelve el informe con prompt_mejora. No toca el puntaje."""
    if not report:
        return report
    existing = str(report.get("prompt_mejora") or "")
    if (
        existing
        and variants_block_first(existing)
        and not mostly_spanish(existing)
        and not contains_asset_reference(existing)
        and shots_use_variant_variables(existing)
    ):
        return report
    updated = dict(report)
    updated["prompt_mejora"] = build_improvement_prompt(report)
    return updated
