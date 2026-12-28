from pathlib import Path

import cv2
import numpy as np

from app.config import default_thresholds
from app.pipeline import run_analysis
from app.product_match import closest_reference, compare_product, findings_from_payload, pick_sharp_frames
from app.prompt_mejora import build_improvement_prompt
from app.report import build_report, safety_from_risk, safety_label
from tests.test_motion import _write_mp4, blank, draw_watch


def _jpeg(path: Path, color: tuple[int, int, int]) -> Path:
    image = np.zeros((240, 240, 3), dtype=np.uint8)
    image[:] = color
    cv2.circle(image, (120, 120), 70, (20, 20, 20), -1)
    cv2.imwrite(str(path), image)
    return path


def _mismatch_payload() -> dict:
    return {
        "match": False,
        "severity": "alto",
        "mismatches": [
            {
                "timestamp_s": 1.2,
                "variant": "reloj plateado con esfera negra",
                "differences": ["diseño de la esfera", "subesferas", "ventana de fecha"],
                "reason_es": (
                    "El reloj de pulsera plateado con esfera negra que aparece en el video "
                    "difiere del reloj de pulsera correspondiente que se vende en cuanto al diseño de la esfera."
                ),
            }
        ],
        "notes": "La esfera del video es minimalista y no copia la de la ficha.",
    }


def test_closest_reference_prefers_similar_color():
    gold = np.zeros((80, 80, 3), dtype=np.uint8)
    gold[:] = (20, 180, 220)
    silver = np.zeros((80, 80, 3), dtype=np.uint8)
    silver[:] = (190, 190, 190)
    frame = silver.copy()
    chosen = closest_reference(
        frame,
        [("gold", gold, "/gold.jpg"), ("silver", silver, "/silver.jpg")],
    )
    assert chosen is not None
    assert chosen[0] == "silver"


def test_pick_sharp_frames_prefers_detail():
    blur = np.full((80, 80, 3), 40, dtype=np.uint8)
    sharp = blur.copy()
    cv2.rectangle(sharp, (10, 10), (70, 70), (255, 255, 255), 2)
    cv2.line(sharp, (10, 40), (70, 40), (0, 0, 0), 1)
    chosen = pick_sharp_frames({0.0: blur, 1.0: sharp, 1.2: sharp}, limit=2)
    assert chosen
    assert any(stamp in {1.0, 1.2} for stamp, _frame, _score in chosen)


def test_mocked_mismatch_raises_risk_and_feeds_prompt(tmp_path: Path):
    ref = _jpeg(tmp_path / "ficha.jpg", (180, 180, 190))
    frame = np.zeros((240, 240, 3), dtype=np.uint8)
    frame[:] = (30, 30, 30)
    cv2.circle(frame, (120, 120), 60, (200, 200, 200), -1)

    def fake_vision(_refs, _frames):
        return {"status": "ok", "detail": "visión simulada", "payload": _mismatch_payload()}

    product = compare_product(
        [("ref01", ref, "https://tienda.example/ficha.jpg")],
        {1.2: frame, 2.0: frame},
        tmp_path / "evidence",
        "analisis1",
        4.0,
        "https://tienda.example/producto/modelo/",
        vision_fn=fake_vision,
    )
    assert product["status"] == "ok"
    assert product["findings"]
    finding = product["findings"][0]
    assert finding["type"] == "product_mismatch"
    assert "diseño de la esfera" in finding["reason"]
    assert product["comparison"]["pairs"]
    assert product["risk_score"] == 62

    video = {
        "id": "v",
        "filename": "clip.mp4",
        "duration_s": 4.0,
        "width": 360,
        "height": 640,
        "fps": 25,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "h264",
        "audio_codec": "",
        "size_bytes": 1,
        "parent_id": None,
    }
    motion = {
        "duration_s": 4.0,
        "real_motion_s": 3.5,
        "cut_s": 0.0,
        "cut_count": 0,
        "shot_count": 1,
        "transition_count": 0,
        "static_ratio": 0.05,
        "repeated_frame_ratio": 0.0,
        "low_variation_s": 0.2,
        "longest_low_variation_s": 0.2,
        "slideshow": False,
        "interval_counts": {},
        "segments": [],
        "shots": [],
        "loop_observation": None,
        "component_sum": 4.0,
        "components": {},
        "risk_score": 4.0,
        "technical_severity_peak": 4.0,
        "score_formula": "El riesgo visual mostrado es 4.00.",
        "category": "sin_alertas_importantes",
        "confidence": 1.0,
        "confidence_formula": "muestreo",
        "participation": {
            "available": True,
            "discount_static_peak": True,
            "real_presenter_motion": True,
            "detail": "Hay movimiento.",
            "still_frame_risk": 0,
        },
        "findings": [],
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
        "has_audio": False,
        "silence": None,
        "transcript": {"status": "unavailable", "detail": "sin transcripción", "text": "", "segments": []},
        "music": {"available": False, "detail": ""},
    }
    report = build_report(
        video,
        "analisis1",
        motion,
        empty,
        empty,
        audio,
        [],
        [],
        default_thresholds(),
        [],
        product=product,
    )
    assert report["global_risk_score"] >= 62
    assert report["safety_score"] == safety_from_risk(report["global_risk_score"])
    assert report["safety_score"] < 50
    assert safety_label(report["global_risk_score"]) == "Riesgo alto"
    assert report["modules"]["product"]["findings"]
    prompt = report["prompt_mejora"]
    assert "1.2" in prompt or "0:01.2" in prompt
    assert "esfera" in prompt.lower()
    assert "9:16" not in prompt
    assert "Formato vertical" not in prompt


def test_missing_api_key_keeps_comparison_without_changing_risk(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    ref = _jpeg(tmp_path / "ficha.jpg", (180, 180, 190))
    frame = np.zeros((120, 120, 3), dtype=np.uint8)
    product = compare_product(
        [("ref01", ref, "https://tienda.example/ficha.jpg")],
        {0.5: frame},
        tmp_path / "evidence",
        "analisis2",
        2.0,
        "https://tienda.example/producto/modelo/",
    )
    assert product["status"] == "unavailable"
    assert "OPENAI_API_KEY" in product["detail"]
    assert product["risk_score"] is None
    assert product["findings"] == []
    assert product["comparison"]["pairs"]
    get_settings.cache_clear()


def test_analysis_without_product_url_keeps_offline_report(tmp_path: Path):
    path = tmp_path / "mano.mp4"
    frames = []
    for index in range(25 * 4):
        canvas = draw_watch(blank(w=360, h=640, color=(24, 28, 36)), (40 + (index % 12), 180, 180))
        frames.append(canvas)
    _write_mp4(path, frames, fps=25)
    video = {
        "id": "voff",
        "filename": "mano.mp4",
        "duration_s": 4.0,
        "width": 360,
        "height": 640,
        "fps": 25,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "mp4v",
        "audio_codec": "",
        "size_bytes": path.stat().st_size,
        "parent_id": None,
    }

    def progress(_value, _label):
        return None

    report = run_analysis(video, "sin-ficha", path, tmp_path / "ev", default_thresholds(), progress)
    assert "product" not in report["modules"]
    assert "9:16" not in (report.get("prompt_mejora") or "")


def test_pipeline_uses_selected_references_and_mocked_vision(tmp_path: Path):
    path = tmp_path / "mano.mp4"
    frames = []
    for index in range(25 * 3):
        frames.append(draw_watch(blank(w=360, h=640, color=(24, 28, 36)), (50, 180, 180)))
    _write_mp4(path, frames, fps=25)
    ref = _jpeg(tmp_path / "ficha.jpg", (200, 200, 210))
    video = {
        "id": "vprod",
        "filename": "mano.mp4",
        "duration_s": 3.0,
        "width": 360,
        "height": 640,
        "fps": 25,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "mp4v",
        "audio_codec": "",
        "size_bytes": path.stat().st_size,
        "parent_id": None,
    }

    def progress(_value, _label):
        return None

    def fake_vision(_refs, _frames):
        return {"status": "ok", "detail": "visión simulada", "payload": _mismatch_payload()}

    report = run_analysis(
        video,
        "con-ficha",
        path,
        tmp_path / "ev2",
        default_thresholds(),
        progress,
        product_refs=[("ref01", ref, "https://tienda.example/ficha.jpg")],
        product_url="https://tienda.example/producto/modelo/",
        vision_fn=fake_vision,
    )
    assert report["modules"]["product"]["status"] == "ok"
    assert any(item["type"] == "product_mismatch" for item in report["findings"])
    assert report["global_risk_score"] >= 62
    assert report["safety_label"] == "Riesgo alto"
    assert "ficha" in report["prompt_mejora"]
    assert "esfera" in report["prompt_mejora"].lower()
    assert "0:01.2" in report["prompt_mejora"]
    assert report["modules"]["product"]["comparison"]["pairs"]


def test_findings_from_payload_mirror_listing_language():
    findings = findings_from_payload(_mismatch_payload(), 5)
    assert findings[0]["reason"].startswith("El reloj de pulsera plateado")
    prompt = build_improvement_prompt(
        {
            "metadata": {"duration_s": 5},
            "findings": findings,
            "policies": [],
            "modules": {"audio": {"ocr_fragments": [], "transcript": {"text": "", "segments": []}}},
        }
    )
    assert "0:01.2" in prompt
    assert "ficha" in prompt
