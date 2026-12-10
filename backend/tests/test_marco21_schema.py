"""Pruebas del parser/esquema/comparador Marco 2.1 IA (sin red)."""

from __future__ import annotations

import json

from app.marco21_ia_reprocess import (
    build_phase3_from_reprocess,
    build_phase4_from_reprocess,
    field_stats,
    reprocess_one,
)
from app.marco21_schema import (
    STATE_FALSE,
    STATE_TRUE,
    STATE_UNKNOWN,
    normalize_provider_payload,
    ternary_state,
)
from app.providers.sequence_contract import extract_openai_message_text, parse_json_object
from app.version import DETECTOR_VERSION


def test_ternary_true_false_null():
    assert ternary_state(True) == STATE_TRUE
    assert ternary_state(False) == STATE_FALSE
    assert ternary_state(None) == STATE_UNKNOWN
    assert ternary_state("null") == STATE_UNKNOWN
    assert DETECTOR_VERSION == "2.0.0"


def test_normalize_absent_vs_false():
    norm = normalize_provider_payload({"persona_real": False}, provider="test")
    assert norm["fields"]["person_visible"]["state"] == STATE_FALSE
    assert norm["fields"]["slideshow_detected"]["state"] == STATE_UNKNOWN
    assert "slideshow_detected" in norm["absent_fields"]


def test_normalize_null_is_unknown_not_false():
    norm = normalize_provider_payload({"slideshow": None, "persona_real": True}, provider="t")
    assert norm["fields"]["slideshow_detected"]["state"] == STATE_UNKNOWN
    assert norm["fields"]["person_visible"]["state"] == STATE_TRUE


def test_parse_full_json():
    raw = parse_json_object('{"slideshow": false, "persona_real": true}')
    assert raw["slideshow"] is False
    assert raw.get("parse_error") is not True


def test_parse_json_with_prefix_suffix():
    text = 'Aqui va el analisis:\n```json\n{"slideshow": true, "persona_real": false}\n```\nfin'
    raw = parse_json_object(text)
    assert raw.get("slideshow") is True
    assert raw.get("persona_real") is False


def test_parse_truncated_json_repair():
    # Truncado a mitad de hallazgos (como en la corrida real)
    text = (
        '```json\n{\n  "slideshow": true,\n  "usa_fotografias": true,\n'
        '  "persona_real": true,\n  "producto_fisico": true,\n'
        '  "confianza_global": 0.9,\n  "hallazgos": [\n'
        '    {"timestamp_inicio": 0.0, "descripcion_visual": "foto'
    )
    raw = parse_json_object(text)
    assert raw.get("slideshow") is True
    assert raw.get("usa_fotografias") is True
    assert raw.get("repair_mode") in {"truncated_repair", "partial_bools", "brace_slice"}


def test_parse_empty_content():
    raw = parse_json_object("")
    assert raw["parse_error"] is True
    raw2 = parse_json_object(None)
    assert raw2["parse_error"] is True


def test_field_name_aliases():
    norm = normalize_provider_payload(
        {"person_visible": True, "slideshow_detected": False},
        provider="en",
    )
    assert norm["fields"]["person_visible"]["state"] == STATE_TRUE
    assert norm["fields"]["slideshow_detected"]["state"] == STATE_FALSE


def test_segments_without_timestamps():
    norm = normalize_provider_payload(
        {
            "hallazgos": [
                {"descripcion_visual": "foto estática del reloj", "caracteristica": "usa_fotografias"}
            ]
        }
    )
    assert len(norm["static_segments"]) == 1
    assert norm["static_segments"][0]["start_s"] is None


def test_openai_message_list_content():
    text = extract_openai_message_text(
        {"content": [{"type": "text", "text": '{"slideshow": false}'}]}
    )
    assert "slideshow" in text


def test_phase3_insufficient_and_null_not_false():
    rows = [
        {
            "case_id": "a1",
            "archivo": "a1.mp4",
            "normalized": normalize_provider_payload({"slideshow": True, "persona_real": True}),
            "coverage": {"known": 2},
        },
        {
            "case_id": "a2",
            "archivo": "a2.mp4",
            "normalized": normalize_provider_payload({"slideshow": True, "persona_real": True}),
            "coverage": {"known": 2},
        },
        {
            "case_id": "a3",
            "archivo": "a3.mp4",
            "normalized": normalize_provider_payload({"slideshow": False, "persona_real": True}),
            "coverage": {"known": 2},
        },
    ]
    # unknown-only field → insuficiente
    stats = field_stats(
        [
            {"normalized": normalize_provider_payload({})},
            {"normalized": normalize_provider_payload({})},
        ],
        "slideshow_detected",
    )
    assert stats["n_known"] == 0
    assert stats["suficiente"] is False

    reprocessed = {
        "casos": [
            {
                "case_id": "t1",
                "asserted_group_meta": "aprobado_afirmado",
                "providers": {"claude": {**rows[0], "case_id": "t1"}},
            },
            {
                "case_id": "t2",
                "asserted_group_meta": "aprobado_afirmado",
                "providers": {"claude": {**rows[1], "case_id": "t2"}},
            },
            {
                "case_id": "t3",
                "asserted_group_meta": "aprobado_afirmado",
                "providers": {"claude": {**rows[2], "case_id": "t3"}},
            },
            {
                "case_id": "f1",
                "asserted_group_meta": "penalizado_afirmado",
                "providers": {
                    "claude": {
                        "case_id": "f1",
                        "archivo": "f1.mp4",
                        "normalized": normalize_provider_payload(
                            {"slideshow": True, "persona_real": True, "usa_fotografias": True}
                        ),
                        "coverage": {"known": 3},
                    }
                },
            },
            {
                "case_id": "f2",
                "asserted_group_meta": "penalizado_afirmado",
                "providers": {
                    "claude": {
                        "case_id": "f2",
                        "archivo": "f2.mp4",
                        "normalized": normalize_provider_payload(
                            {"slideshow": True, "persona_real": True, "usa_fotografias": True}
                        ),
                        "coverage": {"known": 3},
                    }
                },
            },
            {
                "case_id": "f3",
                "asserted_group_meta": "penalizado_afirmado",
                "providers": {
                    "claude": {
                        "case_id": "f3",
                        "archivo": "f3.mp4",
                        "normalized": normalize_provider_payload(
                            {"slideshow": True, "persona_real": False, "usa_fotografias": True}
                        ),
                        "coverage": {"known": 3},
                    }
                },
            },
        ]
    }
    phase3 = build_phase3_from_reprocess(reprocessed, provider="claude")
    assert phase3["campos"]["slideshow_detected"]["estado"] in {"ok", "insuficiente"}
    # null no convierte unknown en false
    assert phase3["campos"]["camera_moving"]["estado"] == "insuficiente"


def test_phase4_acuerdo_na_when_no_comparable():
    reprocessed = {
        "casos": [
            {
                "case_id": "x",
                "archivo": "x.mp4",
                "providers": {
                    "openai": {
                        "normalized": normalize_provider_payload({}),
                        "coverage": {"known": 0, "coverage": 0},
                    },
                    "claude": {
                        "normalized": normalize_provider_payload({"slideshow": True}),
                        "coverage": {"known": 1, "coverage": 0.1},
                    },
                },
            }
        ]
    }
    phase4 = build_phase4_from_reprocess(reprocessed)
    assert phase4["campos_comparables"] == 0
    assert phase4["acuerdo"] == "N/A"


def test_phase4_agreement_with_partial_coverage():
    reprocessed = {
        "casos": [
            {
                "case_id": "y",
                "archivo": "y.mp4",
                "providers": {
                    "openai": {
                        "normalized": normalize_provider_payload(
                            {"slideshow": True, "persona_real": True}
                        ),
                        "coverage": {"known": 2, "coverage": 0.2},
                    },
                    "claude": {
                        "normalized": normalize_provider_payload(
                            {"slideshow": True, "persona_real": False, "producto_fisico": True}
                        ),
                        "coverage": {"known": 3, "coverage": 0.3},
                    },
                },
            }
        ]
    }
    phase4 = build_phase4_from_reprocess(reprocessed)
    assert phase4["campos_comparables"] == 2
    assert phase4["campos_coincidentes"] == 1
    assert phase4["desacuerdos"] == 1
    assert phase4["acuerdo"] == 0.5


def test_reprocess_one_from_parse_error_texto():
    analysis = {
        "case_id": "demo",
        "archivo": "demo.mp4",
        "features": {"slideshow": None},
        "multimodal_raw": {
            "parse_error": True,
            "texto": '```json\n{"slideshow": true, "persona_real": false, "usa_fotografias": true, "hallazgos": [{"x":',
        },
        "usage": {"completion_tokens": 1600},
    }
    result = reprocess_one(analysis, "claude")
    assert result["normalized"]["fields"]["slideshow_detected"]["state"] == STATE_TRUE
    assert result["original_features_slideshow"] is None
    assert result["coverage"]["known"] >= 2
