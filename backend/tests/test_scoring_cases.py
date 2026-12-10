"""Perfiles inspirados en dos videos reales. No calibran un predictor de sanciones.

El caso A conserva el hallazgo de una pantalla final corta. El caso B, con
movimiento continuo y un texto mal escrito, no pasa a riesgo alto.
Los umbrales por defecto no se mueven para forzar esas etiquetas.
"""

from __future__ import annotations

import json
import math

import cv2

from app.claims import find_claims
from app.config import default_thresholds
from app.motion import analyze_samples
from app.report import global_category, global_score
from app.version import DETECTOR_VERSION
from tests.test_motion import blank, draw_watch, samples_from


STATIC_TYPES = {"frozen", "static", "end_card", "black", "slideshow"}


def test_defaults_stay_independent_of_two_labeled_examples():
    settings = default_thresholds()
    assert settings["high_hold_s"] == 3.0
    assert settings["min_finding_s"] == 1.2
    assert settings["sat_hold_s"] == 4.0
    assert settings["gw_visual"] == 0.5
    assert DETECTOR_VERSION == "2.0.0"


def test_average_cannot_hide_a_visual_finding():
    modules = {
        "visual": {
            "risk_score": 42.0,
            "status": "ok",
            "category": "revisar",
            "technical_severity_peak": 42.0,
        },
        "commercial": {"risk_score": 0.0, "status": "ok", "category": "sin_alertas_importantes"},
        "product": {"risk_score": None, "status": "skipped", "category": None},
        "ai": {"risk_score": 0.0, "status": "ok", "category": "sin_alertas_importantes"},
        "audio": {"risk_score": 0.0, "status": "ok", "category": "sin_alertas_importantes"},
    }
    score, formula, _components, average, peak = global_score(modules, default_thresholds())
    assert average < peak
    assert score == peak
    assert "TikTok" in formula
    assert global_category(modules, score) == "revisar"


def test_case_a_profile_keeps_the_short_static_ending():
    """Movimiento y una pantalla final de menos de high_hold_s.

    Parece el caso sancionado (cierre quieto de alrededor de 1,7 s), pero el
    resultado esperado es el hallazgo, no una etiqueta de sanción.
    """
    settings = default_thresholds()
    frames = []
    for index in range(28):
        image = blank()
        cv2.ellipse(image, (30 + index * 4, 40 + index * 3), (48, 70), 0, 0, 360, (40, 170, 220), -1)
        frames.append(image)
    frames += [draw_watch(blank(), (30, 170, 220))] * 8
    frames += [draw_watch(blank(), (40, 40, 210))] * 3
    card = blank(color=(12, 12, 12))
    cv2.rectangle(card, (40, 90), (120, 150), (230, 230, 230), -1)
    frames += [card] * 9
    result = analyze_samples(samples_from(frames), duration=len(frames) / 5.0, settings=settings)
    endings = [item for item in result["findings"] if item["type"] in {"end_card", "frozen", "static"}]
    assert endings, result["interval_counts"]
    ending = max(endings, key=lambda item: item["end_s"])
    assert ending["end_s"] - ending["start_s"] < settings["high_hold_s"]
    assert ending["severity"] == "revisar"
    assert ending["technical_severity"] > 0
    assert ending["evidence"] == []
    assert "mad" in ending["metrics"]
    assert "sanción" in ending["reason"].lower()
    assert result["risk_score"] >= ending["technical_severity"]
    assert result["technical_severity_peak"] >= ending["technical_severity"]
    assert result["component_sum"] < result["technical_severity_peak"]
    assert result["category"] == "revisar"
    assert result["shot_count"] >= 1
    assert "repeated_frame_ratio" in result
    changes = [item for item in result["findings"] if item["type"] == "aspect_change"]
    assert changes
    assert changes[0]["module"] == "product"
    assert changes[0]["technical_severity"] > 0


def test_case_b_profile_is_not_an_infraction():
    """Movimiento casi continuo y un OCR mal escrito.

    Parece el caso sin sanción conocida. El texto genera una alerta tipográfica
    y no una afirmación de agua marcada como falsa, ni riesgo alto.
    """
    settings = default_thresholds()
    frames = []
    for index in range(60):
        image = blank()
        x = int(80 + 45 * math.sin(index * 0.55))
        y = int(120 + 50 * math.cos(index * 0.37))
        cv2.ellipse(image, (x, y), (36, 48), 0, 0, 360, (50, 190, 230), -1)
        frames.append(image)
    result = analyze_samples(samples_from(frames), duration=len(frames) / 5.0, settings=settings)
    assert not any(item["type"] in STATIC_TYPES for item in result["findings"])
    assert result["slideshow"] is False
    assert result["real_motion_s"] > result["duration_s"] * 0.75
    assert result["category"] != "riesgo_alto"
    assert result["technical_severity_peak"] == 0

    text = find_claims([{"t": 2.0, "text": "WATER REEISTANT", "source": "ocr"}])
    assert text["typos"]
    assert text["risk_score"] == 0
    assert all(item["group"] != "agua" for item in text["claims"])
    typo = text["typos"][0]
    assert typo["distance"] <= 2
    assert "falsa" in typo["note"]
    modules = {
        "visual": {
            "risk_score": result["risk_score"],
            "status": "ok",
            "category": result["category"],
            "technical_severity_peak": result["technical_severity_peak"],
        },
        "commercial": {"risk_score": text["risk_score"], "status": "ok", "category": text["category"]},
        "product": {"risk_score": None, "status": "skipped", "category": None},
        "ai": {"risk_score": 0.0, "status": "ok", "category": "sin_alertas_importantes"},
        "audio": {"risk_score": 0.0, "status": "ok", "category": "sin_alertas_importantes"},
    }
    score, _formula, _components, _average, peak = global_score(modules, settings)
    assert peak == 0
    assert score < 25
    assert global_category(modules, score) != "riesgo_alto"


def test_exact_claim_stays_separate_from_a_typo():
    exact = find_claims([{"t": 1.0, "text": "water resistant 50M", "source": "ocr"}])
    assert any(item["group"] == "agua" for item in exact["claims"])
    assert exact["risk_score"] >= 20
    typo_phrases = {item["phrase"] for item in exact["typos"]}
    assert "water resistant" not in typo_phrases


def test_moderation_outcome_is_manual_and_keeps_the_report(client):
    from app.store import create_analysis, get_analysis, insert_video, now, update_analysis

    insert_video(
        {
            "id": "vidcaso",
            "filename": "caso.mp4",
            "stored_name": "original.mp4",
            "parent_id": None,
            "sha256": "abc",
            "duration_s": 14.2,
            "width": 720,
            "height": 1280,
            "fps": 24,
            "has_audio": 0,
            "video_codec": "h264",
            "audio_codec": "",
            "size_bytes": 10,
            "aspect": "9:16",
            "created_at": now(),
        }
    )
    create_analysis("an1", "vidcaso")
    report = {
        "category": "revisar",
        "category_label": "REVISAR",
        "global_risk_score": 19,
        "detector_confidence": 0.8,
        "summary": "Hallazgo estático.",
        "findings": [{"type": "end_card", "severity": "revisar"}],
        "detector_version": DETECTOR_VERSION,
        "global_average": 12.0,
        "visual_severity_peak": 42.0,
        "modules": {
            "visual": {
                "real_motion_s": 12.5,
                "low_variation_s": 1.67,
                "longest_low_variation_s": 1.67,
                "static_ratio": 0.12,
                "repeated_frame_ratio": 0.1,
            }
        },
    }
    update_analysis("an1", status="done", report_json=json.dumps(report), finished_at=now())
    listed = client.get("/api/history")
    assert listed.status_code == 200
    item = listed.json()["items"][0]
    assert item["moderation_outcome"] == "pendiente"
    assert item["detector_version"] == DETECTOR_VERSION
    assert item["visual_severity_peak"] == 42.0
    assert item["longest_low_variation_s"] == 1.67
    assert "no bastan" in listed.json()["calibration_note"]

    saved = client.put(
        "/api/analyses/an1/moderation",
        json={"outcome": "sancionado", "note": "Anotado a mano tras la revisión de la cuenta."},
    )
    assert saved.status_code == 200
    assert saved.json()["moderation_outcome"] == "sancionado"
    stored = get_analysis("an1")
    assert stored["report"]["global_risk_score"] == 19
    assert stored["report"]["findings"][0]["type"] == "end_card"

    unknown = client.put("/api/analyses/an1/moderation", json={"outcome": "sin_sancion_conocida", "note": ""})
    assert unknown.status_code == 200
    assert unknown.json()["moderation_outcome"] == "sin_sancion_conocida"
    rejected = client.put("/api/analyses/an1/moderation", json={"outcome": "aprobado"})
    assert rejected.status_code == 422
