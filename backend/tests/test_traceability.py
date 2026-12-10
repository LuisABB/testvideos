"""La trazabilidad no mezcla moderación, riesgo y gravedad, ni reescribe informes viejos."""

import json
import sqlite3
from pathlib import Path

import cv2

from app.config import PROJECT_ROOT, default_thresholds
from app.moderation_record import apply_to_analyses, documented_acceptance, write_registry
from app.motion import analyze_samples
from app.report import to_markdown
from tests.test_motion import blank, samples_from


def test_accepted_result_keeps_provenance_and_does_not_invent_a_date(tmp_path: Path):
    record = documented_acceptance()
    assert record["archivo"] == "87a92295413dc441eff85a33f4ef617f.mp4"
    assert record["resultado_moderacion"] == "aceptado"
    assert record["procedencia"] == "indicado por el usuario"
    assert record["fecha_resultado"] is None
    saved = write_registry(tmp_path / "moderacion_documentada.json")
    assert json.loads((tmp_path / "moderacion_documentada.json").read_text(encoding="utf-8"))["fecha_resultado"] is None
    assert saved["procedencia"] == "indicado por el usuario"

    database = tmp_path / "app.db"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE videos (id TEXT PRIMARY KEY, filename TEXT)")
    connection.execute(
        """
        CREATE TABLE analyses (
            id TEXT PRIMARY KEY,
            video_id TEXT,
            report_json TEXT,
            moderation_outcome TEXT,
            moderation_note TEXT,
            moderation_updated_at TEXT
        )
        """
    )
    report = {"global_risk_score": 46.95, "visual_severity_peak": 46.95, "findings": [{"type": "frozen"}]}
    connection.execute("INSERT INTO videos VALUES ('v1', ?)", (record["archivo"],))
    connection.execute(
        "INSERT INTO analyses VALUES ('a1', 'v1', ?, 'pendiente', NULL, NULL)",
        (json.dumps(report),),
    )
    connection.commit()
    connection.close()
    before = default_thresholds()
    updated = apply_to_analyses(database)
    assert updated == ["a1"]
    assert default_thresholds() == before
    check = sqlite3.connect(database)
    row = check.execute("SELECT report_json, moderation_outcome, moderation_note, moderation_updated_at FROM analyses").fetchone()
    check.close()
    assert json.loads(row[0])["global_risk_score"] == 46.95
    assert json.loads(row[0])["findings"][0]["type"] == "frozen"
    assert row[1] == "aceptado"
    assert "indicado por el usuario" in row[2]
    assert row[3] is None


def test_short_loop_keeps_its_interval_without_becoming_a_finding():
    frames = []
    for index in range(3):
        image = blank()
        cv2.circle(image, (30 + index * 40, 80), 18, (20, 180, 255), -1)
        frames.append(image)
    frames = frames + frames
    frames.append(blank(color=(90, 20, 20)))
    frames.append(blank(color=(20, 90, 20)))
    before = default_thresholds()
    result = analyze_samples(samples_from(frames), duration=len(frames) / 5.0)
    assert default_thresholds() == before
    observation = result["loop_observation"]
    assert observation is not None
    assert observation["duration_s"] < before["min_finding_s"]
    assert observation["entra_en_hallazgo"] is False
    assert observation["start_s"] < observation["end_s"]
    assert observation["period_s"] > 0
    assert not any(item["type"] == "loop" for item in result["findings"])
    assert result["risk_score"] == max(result["component_sum"], result["technical_severity_peak"])


def test_report_keeps_metrics_separate_and_old_reports_still_render():
    current = {
        "analysis_id": "nuevo",
        "filename": "87a92295413dc441eff85a33f4ef617f.mp4",
        "disclaimer": "No es una aprobación de TikTok.",
        "category_label": "REVISAR",
        "global_risk_score": 46.95,
        "visual_severity_peak": 46.95,
        "detector_confidence": 1,
        "detector_version": "2.0.0",
        "global_formula": "max(promedio, gravedad).",
        "summary": "Hay un tramo estático.",
        "modules": {
            "visual": {"title": "Riesgo visual", "status": "ok", "status_detail": "Local.", "risk_score": 46.95, "score_formula": "gravedad del tramo", "findings": []},
            "commercial": {"title": "Comercial", "status": "ok", "status_detail": "", "risk_score": 0, "score_formula": "", "findings": []},
            "product": {"title": "Producto", "status": "skipped", "status_detail": "", "risk_score": None, "score_formula": "", "findings": []},
            "ai": {"title": "IA", "status": "ok", "status_detail": "", "risk_score": 0, "score_formula": "", "findings": []},
            "audio": {"title": "Audio", "status": "ok", "status_detail": "", "risk_score": 0, "score_formula": "", "findings": []},
        },
        "findings": [],
        "checklist": [],
        "limitations": [],
    }
    text = to_markdown(current)
    assert "Resultado de moderación" in text
    assert "Riesgo visual" in text
    assert "Gravedad técnica máxima" in text
    assert "46.95" in text
    assert "No es una probabilidad de sanción." in text
    assert "Riesgo global estimado" in text
    assert "Confianza de la medición" in text

    legacy = {
        "analysis_id": "viejo",
        "filename": "video_de_prueba_presentacion.mp4",
        "disclaimer": "Informe anterior.",
        "category_label": "RIESGO ALTO",
        "global_risk_score": 51.32,
        "summary": "Informe anterior.",
        "global_formula": "Fórmula anterior.",
        "modules": {
            "visual": {"title": "Visual", "status": "ok", "status_detail": "", "risk_score": 40, "score_formula": "", "findings": []},
            "commercial": {"title": "Comercial", "status": "ok", "status_detail": "", "risk_score": 0, "score_formula": "", "findings": []},
            "product": {"title": "Producto", "status": "ok", "status_detail": "", "risk_score": 0, "score_formula": "", "findings": []},
            "ai": {"title": "IA", "status": "ok", "status_detail": "", "risk_score": 0, "score_formula": "", "findings": []},
            "audio": {"title": "Audio", "status": "ok", "status_detail": "", "risk_score": 0, "score_formula": "", "findings": []},
        },
        "findings": [],
        "checklist": [],
        "limitations": ["Sin versión de detector."],
    }
    old_text = to_markdown(legacy)
    assert "51.32" in old_text
    assert "anterior" in old_text
    assert "no forma parte de este cálculo" in old_text
    example = PROJECT_ROOT / "ejemplos" / "informe_video_de_prueba.md"
    assert "51.32" in example.read_text(encoding="utf-8")
