"""El veredicto y el texto del informe siguen la seguridad, no el pico de píxeles."""

from app.config import default_thresholds
from app.report import build_report, global_category, safety_band, safety_from_risk, safety_label, to_markdown


def _motion_with_end_card():
    return {
        "duration_s": 15.033,
        "real_motion_s": 10.2,
        "cut_s": 0.4,
        "cut_count": 4,
        "shot_count": 5,
        "transition_count": 4,
        "static_ratio": 0.12,
        "repeated_frame_ratio": 0.0,
        "low_variation_s": 1.9,
        "longest_low_variation_s": 1.9,
        "slideshow": False,
        "interval_counts": {},
        "segments": [],
        "shots": [],
        "loop_observation": None,
        "component_sum": 27.21,
        "components": {"hold": 16.43, "ratio": 10.77},
        "risk_score": 46.95,
        "technical_severity_peak": 46.95,
        "score_formula": (
            "riesgo_visual = min(100, duración). "
            "En este video la suma de componentes es 27.21 y la gravedad técnica máxima es 46.95. "
            "El riesgo visual mostrado es 46.95."
        ),
        "category": "revisar",
        "confidence": 1.0,
        "confidence_formula": "muestreo",
        "participation": {
            "available": True,
            "discount_static_peak": True,
            "real_presenter_motion": True,
            "detail": "Hay movimiento de presentador.",
            "still_frame_risk": 0,
        },
        "findings": [
            {
                "id": "end_card-1",
                "module": "visual",
                "type": "end_card",
                "severity": "revisar",
                "cuenta_en_riesgo": True,
                "start_s": 12.5,
                "end_s": 14.4,
                "title": "Posible pantalla final estática",
                "reason": "El cierre está quieto.",
                "recommendation": "Acórtalo.",
                "confidence": 0.8,
                "confidence_basis": "MAD",
                "metric_name": "mad",
                "metric_value": 0.01,
                "metric_formula": "MAD",
                "metrics": {},
                "technical_severity": 46.95,
                "technical_severity_basis": "duración / 4 s",
                "evidence": [],
            }
        ],
    }


def _report():
    video = {
        "id": "v",
        "filename": "true_07.mp4",
        "duration_s": 15.033,
        "width": 576,
        "height": 766,
        "fps": 24,
        "aspect": "288:383",
        "has_audio": True,
        "video_codec": "h264",
        "audio_codec": "aac",
        "size_bytes": 1,
        "parent_id": None,
    }
    empty = {
        "status": "ok",
        "detail": "",
        "risk_score": 0,
        "formula": "",
        "category": "sin_alertas_importantes",
        "findings": [],
        "notes": [],
        "ocr_status": "ok",
    }
    audio = {
        "status": "ok",
        "detail": "",
        "findings": [],
        "notes": [],
        "has_audio": True,
        "silence": None,
        "transcript": {"status": "unavailable", "detail": "sin transcripción", "text": "", "segments": []},
        "music": {"available": False, "detail": ""},
    }
    return build_report(video, "a1", _motion_with_end_card(), empty, empty, audio, [], [], default_thresholds(), [])


def test_safety_bands_at_80_and_50():
    assert safety_from_risk(16.01) == 83.99
    assert safety_band(20) == "bajo"
    assert safety_label(20) == "Bajo riesgo"
    assert safety_band(20.01) == "revisar"
    assert safety_band(50) == "revisar"
    assert safety_label(50) == "Revisar"
    assert safety_band(50.01) == "alto"
    assert safety_label(100) == "Riesgo alto"
    assert global_category({}, 16.01) == "sin_alertas_importantes"
    assert global_category({"visual": {"category": "revisar"}}, 16.01) == "sin_alertas_importantes"
    assert global_category({}, 42) == "revisar"
    assert global_category({}, 60) == "riesgo_alto"


def test_section_two_uses_the_effective_visual_risk_under_the_override():
    report = _report()
    formula = report["modules"]["visual"]["score_formula"]
    assert "El riesgo visual mostrado es 27.21." in formula
    assert "queda como nota" in formula
    assert "46.95" in formula
    assert report["modules"]["visual"]["risk_score"] == 27.21
    assert report["visual_severity_peak"] == 0
    assert report["safety_score"] == safety_from_risk(report["global_risk_score"])
    assert report["safety_label"] == "Bajo riesgo"
    assert report["category"] == "sin_alertas_importantes"
    end_card = next(item for item in report["findings"] if item["type"] == "end_card")
    assert end_card["severity"] == "info"
    assert end_card["cuenta_en_riesgo"] is False
    assert "pantalla final" not in report["summary"].lower()
    checklist = {item["id"]: item["state"] for item in report["checklist"]}
    assert checklist["estaticos"] == "sin_hallazgos"
    pending_ids = {item["id"] for item in report["comprobaciones_pendientes"]}
    assert "estaticos" not in pending_ids
    text = to_markdown(report)
    assert text.index("## Seguridad estimada") < text.index("## 1. Resumen")
    assert "**83.99**" in text or f"**{report['safety_score']:.2f}**" in text
    assert "Bajo riesgo" in text
    assert "No es una aprobación de TikTok" in text


def test_still_frame_floor_is_the_only_visual_risk_shown():
    motion = _motion_with_end_card()
    motion["participation"] = {
        "available": True,
        "discount_static_peak": False,
        "real_presenter_motion": False,
        "still_frame_risk": 100,
        "detail": "Sin presentador en movimiento.",
    }
    motion["risk_score"] = 41.74
    motion["technical_severity_peak"] = 41.74
    motion["component_sum"] = 10.0
    motion["score_formula"] = (
        "riesgo_visual = min(100, duración). "
        "En este video la suma de componentes es 10.00 y la gravedad técnica máxima es 41.74. "
        "El riesgo visual mostrado es 41.74."
    )
    motion["findings"] = []
    video = {
        "id": "v", "filename": "false.mp4", "duration_s": 15, "width": 576, "height": 766,
        "fps": 24, "aspect": "3:4", "has_audio": True, "video_codec": "h264", "audio_codec": "aac",
        "size_bytes": 1, "parent_id": None,
    }
    empty = {
        "status": "ok", "detail": "", "risk_score": 0, "formula": "",
        "category": "sin_alertas_importantes", "findings": [], "notes": [], "ocr_status": "ok",
    }
    audio = {
        "status": "ok", "detail": "", "findings": [], "notes": [], "has_audio": True, "silence": None,
        "transcript": {"status": "unavailable", "detail": "", "text": "", "segments": []},
        "music": {"available": False, "detail": ""},
    }
    report = build_report(video, "piso", motion, empty, empty, audio, [], [], default_thresholds(), [])
    formula = report["modules"]["visual"]["score_formula"]
    assert report["modules"]["visual"]["risk_score"] == 100
    assert "riesgo visual mostrado en 100.00" in formula
    assert "mostrado es 41.74" not in formula
