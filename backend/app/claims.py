"""Afirmaciones comerciales en texto ya transcrito u obtenido por OCR.

Una coincidencia no significa que la frase sea falsa. Pide verificación.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

_LEXICON = json.loads((Path(__file__).parent / "data" / "claims.json").read_text(encoding="utf-8"))
_PRICE = re.compile(r"(\$\s?\d+|\d+\s?%|\d+[\d.,]*\s?(?:mxn|pesos))", re.IGNORECASE)
_AI_LABEL = re.compile(
    r"(generad[oa] (por|con) (ia|inteligencia artificial)|hecho con ia|ai[- ]generated|contenido (de|con) ia)",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in folded if unicodedata.category(char) != "Mn")


def _levenshtein(left: str, right: str) -> int:
    if left == right:
        return 0
    if abs(len(left) - len(right)) > 2:
        return max(len(left), len(right))
    previous = list(range(len(right) + 1))
    for index, char in enumerate(left, start=1):
        current = [index]
        for column, other in enumerate(right, start=1):
            current.append(
                min(current[-1] + 1, previous[column] + 1, previous[column - 1] + (char != other))
            )
        previous = current
    return previous[-1]


def _spans(normalized: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", normalized)
    spans = list(tokens)
    spans += [" ".join(tokens[index:index + 2]) for index in range(len(tokens) - 1)]
    spans += [" ".join(tokens[index:index + 3]) for index in range(len(tokens) - 2)]
    return spans


def _typo_for(phrase: str, normalized: str) -> tuple[int, str] | None:
    target = normalize(phrase)
    if len(target) < 6 or target in normalized:
        return None
    allowance = 1 if len(target) < 12 else 2
    best: tuple[int, str] | None = None
    for span in _spans(normalized):
        if len(span) < 6 or abs(len(span) - len(target)) > 2:
            continue
        distance = _levenshtein(span, target)
        if distance == 0 or distance > allowance:
            continue
        if best is None or distance < best[0]:
            best = (distance, span)
    return best


def find_claims(fragments: list[dict]) -> dict:
    """fragments: [{t, text, source}] donde source es ocr o transcript."""
    grouped: dict[str, dict] = {}
    ai_labels: list[dict] = []
    typos: list[dict] = []
    seen_typos: set[tuple[str, str]] = set()
    for fragment in fragments:
        text = fragment.get("text") or ""
        if not text.strip():
            continue
        normalized = normalize(text)
        timestamp = fragment.get("t")
        if _AI_LABEL.search(normalized):
            ai_labels.append({"t": timestamp, "text": text.strip(), "source": fragment.get("source")})
        for group in _LEXICON["groups"]:
            hits = [phrase for phrase in group["phrases"] if normalize(phrase) in normalized]
            if group["id"] == "precio" and _PRICE.search(text):
                hits.append("importe o porcentaje")
            if hits:
                bucket = grouped.setdefault(
                    group["id"],
                    {
                        "group": group["id"],
                        "label": group["label"],
                        "matches": [],
                        "times": [],
                        "examples": [],
                        "severity": "revisar",
                        "note": "Hay que contrastarlo con la ficha real del reloj. No se clasifica como falso.",
                    },
                )
                for hit in hits:
                    if hit not in bucket["matches"]:
                        bucket["matches"].append(hit)
                if timestamp is not None and timestamp not in bucket["times"]:
                    bucket["times"].append(timestamp)
                if len(bucket["examples"]) < 3:
                    bucket["examples"].append(text.strip()[:180])
            for phrase in group["phrases"]:
                if normalize(phrase) in normalized:
                    continue
                near = _typo_for(phrase, normalized)
                if near is None:
                    continue
                distance, seen = near
                key = (normalize(phrase), seen)
                if key in seen_typos:
                    continue
                seen_typos.add(key)
                typos.append(
                    {
                        "phrase": phrase,
                        "seen": seen,
                        "distance": distance,
                        "group": group["id"],
                        "label": group["label"],
                        "t": timestamp,
                        "text": text.strip()[:180],
                        "note": (
                            "Parece un error de escritura. No es una afirmación comercial clasificada como falsa. "
                            "Si la frase correcta promete algo del reloj, hay que contrastarla con la ficha."
                        ),
                    }
                )
    claims = list(grouped.values())
    score = min(100.0, 20.0 * len(claims))
    return {
        "claims": claims,
        "typos": typos,
        "ai_label_texts": ai_labels,
        "risk_score": round(score, 2) if fragments else 0.0,
        "score_formula": (
            "20 puntos por cada tipo de afirmación exacta a verificar (agua, material, garantía, "
            "absoluta, precio, marca), con tope 100. Un parecido tipográfico no suma esos puntos "
            "y no se trata como afirmación falsa. El número no dice que la frase sea falsa."
        ),
        "category": "revisar" if claims or typos else "sin_alertas_importantes",
    }
