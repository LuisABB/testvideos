"""Regresión del informe de 53753. No reescribe el informe guardado ni la fórmula."""

import hashlib
import json
import sqlite3
from pathlib import Path

from app.claims import find_claims
from app.config import PROJECT_ROOT, default_thresholds
from app.media import grab_frames
from app.motion import analyze_video
from app.ocr import read_frames
from app.pipeline import _claim_findings
from app.report import build_report, to_markdown

VIDEO = PROJECT_ROOT / "TRUE" / "True" / "53753fd2a49429666ca9aa2e2ec68243.mp4"
EXAMPLE = PROJECT_ROOT / "ejemplos" / "informe_video_de_prueba.md"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _stored_report() -> str:
    connection = sqlite3.connect(PROJECT_ROOT / "data" / "app.db")
    row = connection.execute(
        """
        SELECT a.report_json
        FROM analyses a
        JOIN videos v ON v.id = a.video_id
        WHERE v.filename = ? AND a.report_json IS NOT NULL
        ORDER BY a.finished_at DESC
        LIMIT 1
        """,
        ("53753fd2a49429666ca9aa2e2ec68243.mp4",),
    ).fetchone()
    connection.close()
    assert row and row[0]
    return row[0]


def test_report_keeps_scores_and_shows_pending_checks():
    before_thresholds = default_thresholds()
    example_before = _sha(EXAMPLE)
    stored_before = _stored_report()
    stored = json.loads(stored_before)
    assert "REEISTANT" in stored_before.upper()
    assert stored["modules"]["visual"]["risk_score"] == 5
    assert stored["global_risk_score"] == 2.94
    assert stored["modules"]["product"]["status"] == "skipped"
    assert stored["modules"]["audio"]["transcript"]["status"] == "unavailable"

    motion, _samples = analyze_video(str(VIDEO), default_thresholds())
    observation = motion["loop_observation"]
    assert observation is not None
    assert observation["entra_en_hallazgo"] is False
    assert observation["start_s"] == 13.564
    assert observation["end_s"] == 14.608
    assert not any(item["type"] == "loop" for item in motion["findings"])
    assert motion["risk_score"] == 5
    assert motion["technical_severity_peak"] == 0

    frames = grab_frames(VIDEO, [float(second) for second in range(0, 16)])
    ocr = read_frames(frames)
    seen = " ".join(fragment["text"] for fragment in ocr["fragments"])
    assert "REEISTANT" in seen.upper()
    claims = find_claims(ocr["fragments"])
    assert claims["risk_score"] == 0
    assert any(item["phrase"].lower() == "water resistant" for item in claims["typos"])

    video = {
        "id": "video-53753",
        "filename": VIDEO.name,
        "duration_s": motion["duration_s"],
        "width": 576,
        "height": 766,
        "fps": 24,
        "aspect": "288:383",
        "has_audio": True,
        "video_codec": "h264",
        "audio_codec": "aac",
        "size_bytes": VIDEO.stat().st_size,
        "parent_id": None,
    }
    commercial = {
        "status": "ok",
        "detail": "Texto leído en local con Tesseract.",
        "risk_score": claims["risk_score"],
        "formula": claims["score_formula"],
        "category": claims["category"],
        "findings": _claim_findings(claims),
        "notes": [],
        "ocr_status": "ok",
    }
    product = {
        "status": "skipped",
        "detail": "No hay fotos del reloj. La fidelidad respecto a tu producto no se comprobó.",
        "risk_score": None,
        "formula": "Sin fotos de referencia no hay puntuación de fidelidad.",
        "category": None,
        "findings": [],
        "notes": [],
    }
    ai = {
        "status": "ok",
        "detail": "Análisis local.",
        "risk_score": 0,
        "formula": "25 puntos por cada indicio visual, tope 100.",
        "category": "sin_alertas_importantes",
        "findings": [],
        "notes": [],
    }
    audio = {
        "status": "ok",
        "detail": "Hay pista de audio.",
        "findings": [],
        "notes": [],
        "has_audio": True,
        "silence": None,
        "transcript": {"status": "unavailable", "detail": "No hay motor de transcripción.", "text": "", "segments": []},
        "music": {"available": False, "detail": "No hay un identificador de música configurado."},
    }
    report = build_report(video, "regresion-53753", motion, commercial, product, ai, audio, [], ocr["fragments"], default_thresholds(), [])
    loop = next(item for item in report["findings"] if item["type"] == "loop_revision")
    assert loop["start_s"] == observation["start_s"]
    assert loop["end_s"] == observation["end_s"]
    assert loop["cuenta_en_riesgo"] is False
    assert loop["technical_severity"] == 0
    assert "no afirma que el bucle infrinja" in loop["reason"]
    assert report["modules"]["visual"]["risk_score"] == 5
    assert report["visual_severity_peak"] == 0
    assert report["global_risk_score"] == 2.94
    typo = next(item for item in report["findings"] if item["type"] == "typo")
    assert "especificaciones reales del producto" in typo["recommendation"]
    assert "ni infractor" in typo["recommendation"]
    pending = {item["id"]: item["texto"] for item in report["comprobaciones_pendientes"]}
    assert "fotografías de referencia" in pending["fidelidad"]
    assert "transcripción" in pending["transcripcion"].lower()
    assert "13.564" in pending["bucle"]
    assert "water resistant" in pending["ocr_agua"]
    text = to_markdown(report)
    assert "Comprobaciones pendientes" in text
    assert "probabilidad de aceptación" not in text.lower()
    assert "probabilidad de sanción" not in text.lower() or "no es una probabilidad de sanción" in text.lower()
    assert default_thresholds() == before_thresholds
    assert _sha(EXAMPLE) == example_before
    assert _stored_report() == stored_before
