"""Pruebas investigación IA Marco 2.1: gate, ceguera, usage, dual, compat 2.0.0."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT, default_thresholds, get_settings
from app.marco21_ia import (
    MultimodalRequiredError,
    analyze_one_ia,
    archive_opencv_outputs,
    require_openai,
    run_phase1_true_openai,
    run_phase2_false_openai,
)
from app.marco21_ia_compare import build_ia_comparison, run_phase4_dual, write_phase3
from app.providers.sequence_contract import BLIND_RESEARCH_PROMPT, prompt_is_label_blind
from app.version import DETECTOR_VERSION


class FakeProvider:
    def __init__(self, name: str, slideshow: bool = False, freeze: bool = False):
        self.name = name
        self.slideshow = slideshow
        self.freeze = freeze
        self.calls = 0

    def analyze_sequences(self, sequences: list[dict], usage_path: Path | None = None) -> dict:
        self.calls += 1
        result = {
            "presentacion_reloj": "en muñeca" if not self.slideshow else "foto de producto",
            "persona_real": not self.slideshow,
            "producto_fisico": True,
            "persona_se_mueve": not self.slideshow,
            "producto_se_mueve": not self.slideshow,
            "movimiento_humano_nivel": "ninguno" if self.slideshow else "medio",
            "movimiento_producto_nivel": "bajo",
            "movimiento_real": not self.slideshow,
            "movimiento_artificial": self.slideshow,
            "solo_movimiento_camara": False,
            "interaccion_persona_producto": not self.slideshow,
            "fondo_estatico": self.freeze or self.slideshow,
            "fondo_cambia": not (self.freeze or self.slideshow),
            "tipo_transiciones": "cortes" if self.slideshow else "ninguna",
            "usa_fotografias": self.slideshow,
            "slideshow": self.slideshow,
            "imagenes_repetidas": self.slideshow,
            "loops": False,
            "congelamientos_prolongados": self.freeze,
            "fotos_pantalla_completa": self.slideshow,
            "zoom_artificial": False,
            "transiciones_simulan_movimiento": self.slideshow,
            "segmentos_fotografia_count": 2 if self.slideshow else 0,
            "duracion_estaticos_total_s": 3.0 if self.freeze else 0.2,
            "tramo_quieto_max_s": 1.9 if self.freeze else 0.4,
            "duracion_dinamica_s": 1.0 if self.slideshow else 8.0,
            "proporcion_dinamica": 0.2 if self.slideshow else 0.8,
            "caracteristicas_recurrentes": ["foto fija"] if self.slideshow else ["mano con reloj"],
            "confianza_global": 0.8,
            "hallazgos": [
                {
                    "timestamp_inicio": 1.0,
                    "timestamp_fin": 2.5,
                    "duracion_s": 1.5,
                    "descripcion_visual": "tramo estático" if self.freeze else "gesto con el reloj",
                    "caracteristica": "congelamientos_prolongados" if self.freeze else "interaccion_persona_producto",
                    "nivel_confianza": 0.7,
                    "evidencia": "secuencia de fotogramas",
                    "relacion_still_frame": "hipótesis experimental",
                }
            ],
        }
        usage = {
            "provider": self.name,
            "model": f"fake-{self.name}",
            "frames_sent": 3,
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "total_tokens": 150,
            "usd_estimado": 0.001,
        }
        if usage_path is not None:
            usage_path.parent.mkdir(parents=True, exist_ok=True)
            usage_path.write_text(json.dumps(usage), encoding="utf-8")
        return {"status": "ok", "provider": self.name, "detail": "fake", "resultado": result, "usage": usage}


def test_prompt_blind_and_version():
    assert prompt_is_label_blind(BLIND_RESEARCH_PROMPT)
    assert "TRUE/FALSE" in BLIND_RESEARCH_PROMPT
    assert DETECTOR_VERSION == "2.0.0"
    assert default_thresholds()["high_hold_s"] == 3.0


def test_require_openai_aborts_without_key(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "none")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(MultimodalRequiredError):
        require_openai(multimodal=True)
    get_settings.cache_clear()


def test_analyze_one_ia_writes_usage(tmp_path):
    before = default_thresholds()
    sample = next((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4"))
    provider = FakeProvider("openai")
    payload = analyze_one_ia(
        sample,
        sample.stem,
        asserted_group="aprobado_afirmado",
        data_dir=tmp_path,
        provider=provider,
    )
    assert payload["modo_analisis"] == "openai"
    assert payload["usage"]["frames_sent"] == 3
    assert payload["asserted_group_meta"] == "aprobado_afirmado"
    usage_file = tmp_path / "experimental" / "ia" / "usage" / "openai" / f"{sample.stem}.json"
    assert usage_file.is_file()
    assert "TRUE" not in json.dumps(payload["multimodal_raw"])
    assert default_thresholds() == before


def test_phases_1_2_3_with_fake_providers(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    # Point EVAL_DIR writes: phases write to app.dataset_eval.EVAL_DIR (project evaluacion).
    # Use monkeypatch on EVAL_DIR for isolation.
    import app.marco21_ia as ia_mod
    import app.marco21_ia_compare as cmp_mod
    import app.penalty_cases as pen_mod

    eval_dir = tmp_path / "evaluacion"
    eval_dir.mkdir()
    monkeypatch.setattr(ia_mod, "EVAL_DIR", eval_dir)
    monkeypatch.setattr(cmp_mod, "EVAL_DIR", eval_dir)
    monkeypatch.setattr(pen_mod, "EVAL_DIR", eval_dir)

    openai = FakeProvider("openai", slideshow=False)
    # Phase 1 would hit all 13 TRUE — expensive extraction. Analyze subset via analyze_one + manual payload.
    true_paths = sorted((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4"))[:2]
    results = []
    for path in true_paths:
        analysis = analyze_one_ia(
            path, path.stem, asserted_group="aprobado_afirmado", data_dir=tmp_path, provider=openai
        )
        results.append({"archivo": path.name, "case_id": path.stem, "analisis": analysis})
    profile = ia_mod._group_profile([{"features": r["analisis"]["features"]} for r in results])
    approved = {
        "version_experimental": "2.1.1-exp",
        "fase": 1,
        "proveedor": "openai",
        "nota": "test",
        "perfil_grupo": profile,
        "resultados": results,
    }
    (eval_dir / "marco21_ia_perfil_aprobados.json").write_text(
        json.dumps(approved), encoding="utf-8"
    )

    false_openai = FakeProvider("openai", slideshow=True, freeze=True)
    false_path = next((PROJECT_ROOT / "FALSE" / "False").glob("*.mp4"))
    pen = analyze_one_ia(
        false_path,
        false_path.stem,
        asserted_group="penalizado_afirmado",
        data_dir=tmp_path,
        provider=false_openai,
    )
    penalized = {
        "version_experimental": "2.1.1-exp",
        "fase": 2,
        "proveedor": "openai",
        "nota": "test",
        "perfil_grupo": ia_mod._group_profile([{"features": pen["features"]}]),
        "resultados": [
            {
                "id_tiktok": false_path.stem,
                "estado": "analizado",
                "segmentos_problematicos": pen["features"]["hallazgos"],
                "analisis": pen,
            }
        ],
    }
    (eval_dir / "marco21_ia_perfil_penalizados.json").write_text(
        json.dumps(penalized), encoding="utf-8"
    )
    comparison = write_phase3()
    assert comparison["n_aprobados"] == 2
    assert comparison["n_penalizados"] == 1
    assert (eval_dir / "marco21_ia_comparacion.md").is_file()
    assert "opencv_proxy" not in json.dumps(comparison)


def test_phase4_disagreements(tmp_path, monkeypatch):
    import app.marco21_ia_compare as cmp_mod

    eval_dir = tmp_path / "evaluacion"
    eval_dir.mkdir()
    monkeypatch.setattr(cmp_mod, "EVAL_DIR", eval_dir)
    monkeypatch.setattr(cmp_mod, "_case_paths_for_dual", lambda: [
        (next((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4")), "caseA", "aprobado_afirmado")
    ])

    openai = FakeProvider("openai", slideshow=False)
    claude = FakeProvider("claude", slideshow=True)
    dual = run_phase4_dual(
        data_dir=tmp_path,
        openai_provider=openai,
        claude_provider=claude,
        reuse_openai=False,
    )
    assert dual["n_videos"] == 1
    assert dual["ganador"] is None
    assert dual["comparaciones"][0]["n_desacuerdos"] >= 1
    assert (eval_dir / "marco21_ia_desacuerdos.json").is_file()
    assert default_thresholds()["sat_hold_s"] == 4.0


def test_archive_helper(tmp_path):
    eval_dir = tmp_path / "evaluacion"
    eval_dir.mkdir()
    data = tmp_path / "data"
    (data / "experimental" / "analyses").mkdir(parents=True)
    (eval_dir / "marco21_hallazgos_aprobados.json").write_text('{"nota":"opencv"}', encoding="utf-8")
    (data / "experimental" / "analyses" / "x.json").write_text("{}", encoding="utf-8")
    result = archive_opencv_outputs(eval_dir=eval_dir, data_dir=data)
    assert (eval_dir / "archivo_opencv_proxy" / "marco21_hallazgos_aprobados.json").is_file()
    assert (data / "experimental" / "archivo_opencv_proxy" / "analyses").is_dir()
    assert result["moved"]
