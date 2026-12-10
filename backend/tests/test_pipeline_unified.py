"""Pruebas del flujo unificado Video (2.1.1-exp + motor 2.0.0)."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import PROJECT_ROOT, default_thresholds
from app.pipeline_unified import (
    build_unified_recommendations,
    run_unified_analysis,
)
from app.version import DETECTOR_VERSION


class FakeProvider:
    def __init__(self, name: str, slideshow: bool = False, foto: bool = False):
        self.name = name
        self.model = f"mock-{name}"
        self.slideshow = slideshow
        self.foto = foto
        self.calls = 0
        self.last_sequences = None

    def analyze_sequences(self, sequences, usage_path=None):
        self.calls += 1
        self.last_sequences = sequences
        if usage_path:
            Path(usage_path).parent.mkdir(parents=True, exist_ok=True)
            Path(usage_path).write_text("{}", encoding="utf-8")
        hallazgos = []
        if self.foto:
            hallazgos.append(
                {
                    "timestamp_inicio": 0.0,
                    "timestamp_fin": 2.0,
                    "descripcion_visual": "Fotografía fija del reloj",
                    "caracteristica": "Acercamiento",
                    "evidencia": "Imagen fija",
                    "nivel_confianza": 0.9,
                }
            )
        else:
            hallazgos.append(
                {
                    "timestamp_inicio": 0.0,
                    "timestamp_fin": 3.0,
                    "descripcion_visual": "Persona real gira la muñeca con el reloj",
                    "caracteristica": "interaccion",
                    "evidencia": "Movimiento del brazo",
                    "nivel_confianza": 0.85,
                }
            )
        return {
            "status": "ok",
            "resultado": {
                "slideshow": self.slideshow,
                "usa_fotografias": self.foto,
                "persona_se_mueve": not self.foto,
                "producto_se_mueve": not self.foto,
                "movimiento_real": not self.foto,
                "interaccion_persona_producto": not self.foto,
                "presentacion_reloj": "mock",
                "confianza_global": 0.8,
                "hallazgos": hallazgos,
                "repair_mode": "full",
            },
            "usage": {"frames_sent": 3, "total_tokens": 10},
        }


def _video_meta(path: Path) -> dict:
    return {
        "id": "vid-test",
        "filename": path.name,
        "duration_s": 5.0,
        "width": 720,
        "height": 1280,
        "fps": 30,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "h264",
        "audio_codec": "",
        "size_bytes": path.stat().st_size,
        "parent_id": None,
        "created_at": "2026-01-01T00:00:00",
    }


def test_unified_gate_off_marks_ia_pending(tmp_path):
    before = default_thresholds()
    sample = next((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4"))
    settings = {**before, "allow_external_ai": False}
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    report = run_unified_analysis(
        _video_meta(sample),
        "analysis-gate-off",
        sample,
        [],
        evidence,
        settings,
        lambda _f, _s: None,
        skip_ia=False,
    )
    assert report["pipeline_version"] == "2.1.1-exp"
    assert report["detector_tecnico"] == "2.0.0"
    assert DETECTOR_VERSION == "2.0.0"
    assert report["detector_version"] == "2.0.0"
    pending = {m["module"] for m in report["modules_status"] if m["status"] == "pendiente"}
    assert "ia_openai" in pending
    assert "ia_claude" in pending
    assert "tecnico_opencv_ffmpeg" in report["modules_executed"]
    assert report["muestreo_ia"]["reutilizado_batch"] is False
    disc = (report["metricas"]["disclaimer"] or "").lower()
    assert "ninguna es probabilidad" in disc
    assert "probabilidad de sanción de tiktok" in (report["disclaimer"] or "").lower() or "pipeline unificado" in (
        report["disclaimer"] or ""
    ).lower()
    assert default_thresholds() == before
    assert before["high_hold_s"] == 3.0


def test_unified_with_mock_providers_fresh_sampling(tmp_path):
    before = default_thresholds()
    sample = next((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4"))
    settings = {**before, "allow_external_ai": True}
    evidence = tmp_path / "a1" / "evidence"
    evidence.mkdir(parents=True)
    # Plant a fake "old batch" path that must NOT be read as this analysis
    old_batch = tmp_path / "experimental" / "ia" / "analyses" / "openai" / "old.json"
    old_batch.parent.mkdir(parents=True, exist_ok=True)
    old_batch.write_text(json.dumps({"hallazgos": [], "slideshow": True}), encoding="utf-8")

    oa = FakeProvider("openai", foto=True)
    cl = FakeProvider("claude", slideshow=True, foto=True)
    report = run_unified_analysis(
        _video_meta(sample),
        "analysis-mock-1",
        sample,
        [],
        evidence,
        settings,
        lambda _f, _s: None,
        openai_provider=oa,
        claude_provider=cl,
    )
    assert oa.calls == 1
    assert cl.calls == 1
    assert report["ia_providers"]["openai"]["status"] == "ejecutado"
    assert report["ia_providers"]["claude"]["status"] == "ejecutado"
    assert len(report["segmentos_ia"]["openai"]) >= 1
    assert report["segmentos_ia"]["openai"][0]["tipo_visual"] == "foto_estatica"
    assert report["metricas"]["cumplimiento_visual"]["valor"] is not None
    assert report["metricas"]["riesgo_tecnico"]["valor"] is not None
    assert report["recomendaciones"]
    assert any("foto" in r["texto"].lower() or "fotografía" in r["texto"].lower() for r in report["recomendaciones"])
    # Fresh frames under this analysis, not the planted batch file
    ia_dir = evidence.parent / "ia_frames"
    assert ia_dir.is_dir()
    assert (evidence.parent / "ia" / "openai.json").is_file()
    saved = json.loads((evidence.parent / "ia" / "openai.json").read_text(encoding="utf-8"))
    assert saved["analysis_id"] == "analysis-mock-1"
    assert "old batch" not in json.dumps(saved).lower()
    # Second analysis_id must not reuse first provider dump as source of truth for a new run
    evidence2 = tmp_path / "a2" / "evidence"
    evidence2.mkdir(parents=True)
    oa2 = FakeProvider("openai", foto=False)
    report2 = run_unified_analysis(
        _video_meta(sample),
        "analysis-mock-2",
        sample,
        [],
        evidence2,
        settings,
        lambda _f, _s: None,
        openai_provider=oa2,
        claude_provider=FakeProvider("claude", foto=False),
    )
    assert report["analysis_id"] == "analysis-mock-1"
    assert report2["analysis_id"] == "analysis-mock-2"
    assert oa2.calls == 1
    assert report2["segmentos_ia"]["openai"][0]["tipo_visual"] in {"video_real", "indeterminado"}
    assert default_thresholds() == before


def test_recommendations_not_tiktok_probability():
    report = {
        "findings": [
            {
                "type": "static_hold",
                "severity": "revisar",
                "start_s": 1.0,
                "end_s": 2.5,
                "recommendation": "Acorta el plano quieto.",
            }
        ]
    }
    providers = {
        "openai": {
            "structured": {
                "informe_fenomenos": {
                    "fenomenos_encontrados": [
                        {
                            "fenomeno": "fotografia_fija",
                            "timestamps_originales": [{"inicio": 0.0, "fin": 1.5}],
                        }
                    ]
                },
                "inconsistencias_modelo": [],
            }
        }
    }
    recs = build_unified_recommendations(report, providers)
    blob = json.dumps(recs, ensure_ascii=False).lower()
    assert "probabilidad" in blob  # disclaimer says it is NOT probability
    assert "no es probabilidad" in blob
    assert any("foto" in r["texto"].lower() or "fotografía" in r["texto"].lower() for r in recs)
