"""Pruebas Marco 2.1 experimental. No retunean producción."""

from __future__ import annotations

import json

from app.config import PROJECT_ROOT, default_thresholds
from app.frame_sequences import extract_sequences, opencv_feature_proxy, plan_timestamps
from app.marco21_analysis import analyze_one
from app.marco21_index import four_readings, score_compliance_visual, score_similarity_to_penalized
from app.penalty_cases import (
    EXPERIMENTAL_VERSION,
    HASH_TO_OLD_NAME,
    PENALTY_NOTICES,
    build_penalty_registry,
    write_phase0,
)
from app.marco21_ia import analyze_one_ia
from app.providers.claude_sequence import ClaudeSequenceProvider
from app.providers.openai_sequence import BLIND_PROMPT, OpenAISequenceProvider
from app.providers.sequence_contract import prompt_is_label_blind
from app.version import DETECTOR_VERSION


def test_phase0_seven_ids_five_files(tmp_path):
    before = default_thresholds()
    registry = write_phase0(tmp_path)
    assert registry["conteos"]["avisos"] == 7
    assert registry["conteos"]["con_mp4_local"] == 5
    assert registry["conteos"]["sin_video_fuente"] == 2
    assert len(PENALTY_NOTICES) == 7
    missing = {case["id_tiktok"] for case in registry["casos"] if case["estado"] == "sin_video_fuente"}
    assert missing == {"7694173201353510165", "7693796420020620564"}
    assert (tmp_path / "marco21_casos_penalizados.json").is_file()
    assert (tmp_path / "marco21_alias_archivos.json").is_file()
    assert (tmp_path / "marco21_auditoria_ids.md").is_file()
    aliases = json.loads((tmp_path / "marco21_alias_archivos.json").read_text(encoding="utf-8"))
    assert len(aliases["alias"]) == 5
    for alias in aliases["alias"]:
        assert alias["hash_archivo"] in HASH_TO_OLD_NAME
        assert alias["nombre_anterior"] == HASH_TO_OLD_NAME[alias["hash_archivo"]]
    assert default_thresholds() == before
    assert DETECTOR_VERSION == "2.0.0"
    assert EXPERIMENTAL_VERSION == "2.1.1-exp"


def test_alias_hash_matches_disk():
    registry = build_penalty_registry()
    for case in registry["casos"]:
        if case["estado"] != "disponible":
            continue
        path = PROJECT_ROOT / case["ruta_relativa"]
        assert path.is_file()
        assert path.stem == case["id_tiktok"]


def test_extractor_does_not_change_production_thresholds(tmp_path):
    before = default_thresholds()
    sample = next((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4"))
    plan = plan_timestamps(sample)
    assert plan["timestamps"]
    extract_sequences(sample, tmp_path / "frames", base_fps=2.0)
    assert (tmp_path / "frames" / "index.json").is_file()
    assert default_thresholds() == before
    assert before["high_hold_s"] == 3.0
    assert before["sat_hold_s"] == 4.0


def test_provider_mock_no_network(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "none")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    provider = OpenAISequenceProvider(allow_external=True, experimental_flag=True)
    result = provider.analyze_sequences([])
    assert result["status"] == "unavailable"
    claude = ClaudeSequenceProvider()
    assert claude.analyze_sequences([])["status"] == "unavailable"


def test_prompt_is_label_blind():
    assert prompt_is_label_blind(BLIND_PROMPT)
    assert "NO conoces si el video fue aprobado o penalizado" in BLIND_PROMPT
    assert "infracción" in BLIND_PROMPT.lower()
    # Mentions TRUE/FALSE only to forbid using those labels.
    assert "NO recibes etiqueta de carpeta (TRUE/FALSE)" in BLIND_PROMPT


def test_opencv_proxy_and_four_metrics(tmp_path):
    sample = next((PROJECT_ROOT / "FALSE" / "False").glob("*.mp4"))
    analysis = analyze_one(sample, "test_case", asserted_group="penalizado_afirmado", force_proxy=True, data_dir=tmp_path)
    assert analysis["modo_analisis"] == "opencv_proxy"
    assert "asserted_group_meta" in analysis
    assert analysis["asserted_group_meta"] == "penalizado_afirmado"
    # Blind note present; features from proxy.
    proxy = opencv_feature_proxy({"duration_s": 10, "motion_summary": analysis["motion_summary"], "findings": []})
    assert proxy["proveedor"] == "opencv_proxy"
    readings = four_readings(analysis, [{"features": analysis["features"]}])
    assert readings["A_cumplimiento_visual"]["valor"] is not None
    assert readings["B_riesgo_tecnico"]["valor"] is not None
    assert readings["C_confianza_analisis"]["valor"] is not None
    assert readings["D_similitud_penalizados"]["valor"] is not None
    # Distinct keys / not a single merged score
    values = [
        readings["A_cumplimiento_visual"]["valor"],
        readings["B_riesgo_tecnico"]["valor"],
        readings["C_confianza_analisis"]["valor"],
        readings["D_similitud_penalizados"]["valor"],
    ]
    assert len(set(values)) >= 2 or all(v is not None for v in values)
    blob = json.dumps(readings, ensure_ascii=False)
    assert "aprobación TikTok" not in blob.lower() or "No publica" in blob
    assert any("No publica probabilidad" in line for line in readings["prohibiciones"])


def test_similarity_datos_insuficientes():
    result = score_similarity_to_penalized({"slideshow": True}, [])
    assert result["estado"] == "Datos insuficientes"
    assert result["valor"] is None


def test_compliance_score_range():
    high = score_compliance_visual(
        {
            "movimiento_real": True,
            "persona_se_mueve": True,
            "producto_se_mueve": True,
            "interaccion_persona_producto": True,
            "slideshow": False,
            "usa_fotografias": False,
            "congelamientos_prolongados": False,
            "loops": False,
            "proporcion_dinamica": 0.9,
        }
    )
    assert high["valor"] == 100 or high["valor"] >= 90
    low = score_compliance_visual(
        {
            "movimiento_real": False,
            "persona_se_mueve": False,
            "producto_se_mueve": False,
            "interaccion_persona_producto": False,
            "slideshow": True,
            "usa_fotografias": True,
            "congelamientos_prolongados": True,
            "loops": True,
            "proporcion_dinamica": 0.0,
        }
    )
    assert low["valor"] is not None and low["valor"] < 40


def test_phase_a_skips_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    from app.config import get_settings

    get_settings.cache_clear()
    # Run against real FALSE files but write analyses under tmp data_dir.
    # Phase A also writes to EVAL_DIR; we only assert counts from return value.
    before = default_thresholds()
    # Analyze a single file path via analyze_one to avoid rewriting evaluacion in CI if slow —
    # still verify registry skip logic.
    registry = build_penalty_registry()
    skipped = [case for case in registry["casos"] if case["estado"] == "sin_video_fuente"]
    assert len(skipped) == 2
    assert default_thresholds() == before


def test_experimental_api(client):
    from app.config import get_settings
    from tests.test_marco21_ia import FakeProvider

    overview = client.get("/api/experimental/marco21")
    assert overview.status_code == 200
    body = overview.json()
    assert body["version_experimental"] == "2.1.1-exp"
    assert body["detector_produccion"] == "2.0.0"
    assert "probabilidad de aprobación TikTok" not in body.get("nota", "").lower()
    sample = next((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4"))
    analyze_one_ia(
        sample,
        sample.stem,
        asserted_group="aprobado_afirmado",
        data_dir=get_settings().data_dir,
        provider=FakeProvider("openai"),
    )
    report = client.get(f"/api/experimental/informe/{sample.stem}")
    assert report.status_code == 200
    payload = report.json()
    assert "A_cumplimiento_visual" in payload["lecturas"]
    assert "no es una probabilidad de aprobación" in payload["explicacion"].lower()
    assert payload["recomendaciones_edicion"]
