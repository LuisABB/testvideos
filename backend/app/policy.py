"""Reglas con fuente, fecha y evidencia. Ninguna se marca como cumplida."""

from __future__ import annotations

import json
from pathlib import Path

_PATH = Path(__file__).parent / "data" / "policies.json"


def load_rules() -> dict:
    return json.loads(_PATH.read_text(encoding="utf-8"))


def relate(signals: dict) -> list[dict]:
    payload = load_rules()
    related_map = {
        "visual_static": signals.get("static_spans", []),
        "static_or_speech": signals.get("static_spans", []) + signals.get("audio_notes", []),
        "claims": signals.get("claim_labels", []),
        "ai": signals.get("ai_notes", []),
        "ai_label": signals.get("ai_label_notes", []),
        "product": signals.get("product_notes", []),
        "offplatform": signals.get("offplatform_notes", []),
        "watermark": signals.get("watermark_notes", []),
        "participation": signals.get("participation_notes", []),
        "general": [],
        "none": [],
    }
    rules = []
    for rule in payload["rules"]:
        item = dict(rule)
        item["related_evidence"] = related_map.get(rule.get("evidence"), [])
        item["fulfilled"] = False
        item["manual_check"] = True
        if not item.get("consulted_at"):
            item["certainty"] = item.get("certainty") or "requiere_verificacion_manual"
        rules.append(item)
    return rules
