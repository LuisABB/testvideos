"""El resultado de TikTok no sale de la carpeta ni del riesgo."""

import json
from pathlib import Path

import pytest

from app.acceptance_registry import (
    apply_tiktok_result,
    audit_records,
    build_registry,
    predictor_status,
    write_registry,
)
from app.config import PROJECT_ROOT, default_thresholds


def _inventory(label: str) -> dict:
    return {
        "ruta_relativa": f"{label}/clip.mp4",
        "etiqueta": label,
        "sha256": "abc123",
        "compatible": "True",
        "error_lectura": "",
    }


def _feature(route: str) -> dict:
    return {
        "ruta_relativa": route,
        "tramo_quieto_max_s": "1.878",
        "transiciones": "4",
        "cortes_s": "1",
        "bucle": "0",
        "cambios_centro": "0",
        "negro_s": "0",
        "texto_ocr": "CURREN",
        "proporcion_fotogramas_repetidos": "0.2",
        "riesgo_visual": "46.95",
        "gravedad_visual": "46.95",
        "riesgo_global_estimado": "46.95",
        "confianza_detector": "1",
        "alerta_visual_actual": "True",
    }


def test_folder_label_and_risk_do_not_become_a_tiktok_result(tmp_path: Path):
    before = default_thresholds()
    true_row = _inventory("TRUE")
    false_row = _inventory("FALSE")
    false_row["ruta_relativa"] = "FALSE/clip.mp4"
    false_row["sha256"] = "def456"
    records = build_registry(
        [true_row, false_row],
        [_feature(true_row["ruta_relativa"]), _feature(false_row["ruta_relativa"])],
        [],
        [],
        [],
    )
    assert [row["resultado_tiktok"] for row in records] == ["desconocido", "desconocido"]
    assert [row["etiqueta_carpeta"] for row in records] == ["TRUE", "FALSE"]
    assert all(row["motivo_tiktok"] is None and row["fecha_resultado"] is None for row in records)
    assert all(row["riesgo_heuristico"]["es_probabilidad"] is False for row in records)
    assert "probabilidad_aceptacion" not in json.dumps(records)
    status = predictor_status(records)
    assert status["estado"] == "no_calibrado"
    assert status["muestra_probabilidades"] is False
    assert default_thresholds() == before
    write_registry(tmp_path, records, status)
    index = (tmp_path / "indice_senales_visuales.csv").read_text(encoding="utf-8")
    assert "riesgo_global" not in index
    assert "46.95" not in index


def test_only_explicit_evidence_is_stored_and_current_sample_is_insufficient():
    evidence = [{
        "archivo": "clip.mp4",
        "resultado_moderacion": "aceptado",
        "procedencia": "indicado por el usuario",
        "fecha_resultado": None,
    }]
    row = _inventory("TRUE")
    row["ruta_relativa"] = "TRUE/clip.mp4"
    high = build_registry([row], [_feature(row["ruta_relativa"])], [], [], evidence)
    low = dict(high[0])
    assert high[0]["resultado_tiktok"] == "aceptado"
    assert high[0]["procedencia"] == "indicado por el usuario"
    assert high[0]["fecha_resultado"] is None
    assert high[0]["motivo_tiktok"] is None
    assert high[0]["etiqueta_carpeta"] == "TRUE"
    row["etiqueta"] = "FALSE"
    changed = build_registry([row], [_feature(row["ruta_relativa"])], [], [], evidence)
    assert changed[0]["resultado_tiktok"] == low["resultado_tiktok"]
    assert changed[0]["etiqueta_carpeta"] == "FALSE"
    status = predictor_status(high)
    assert status["estado"] == "insuficientes_datos"
    assert predictor_status(high, independent_validation=True)["estado"] == "insuficientes_datos"
    assert "51.32" in (PROJECT_ROOT / "ejemplos" / "informe_video_de_prueba.md").read_text(encoding="utf-8")


def _one_record(**hashes):
    row = _inventory("TRUE")
    row["ruta_relativa"] = "TRUE/clip.mp4"
    return build_registry(
        [row],
        [_feature(row["ruta_relativa"])],
        [],
        [],
        [],
        finished_analyses=[{
            "archivo": "clip.mp4",
            "id_analisis": "analisis-1",
            "fecha": "2026-10-22T15:15:32+00:00",
            "version_detector": None,
            "tiene_informe": True,
        }],
        current_hashes=hashes or None,
    )[0]


def test_identifier_stays_when_the_file_hash_changes():
    record = _one_record(**{"clip.mp4": "otro-hash"})
    assert record["id_video"] == "clip"
    assert record["hash_archivo"] == "abc123"
    assert record["archivo_modificado"] is True
    assert record["riesgo_heuristico"]["riesgo_global_estimado"] == "46.95"
    assert record["analisis"][0]["version_detector"] is None
    assert record["analisis"][0]["fecha"] == "2026-10-22T15:15:32+00:00"
    assert "no coincide" in audit_records([record])[0]


def test_duplicate_evidence_stays_unknown_and_duplicate_ids_are_reported():
    row = _inventory("TRUE")
    evidence = [
        {"archivo": "clip.mp4", "resultado_moderacion": "aceptado", "procedencia": "aviso"},
        {"archivo": "clip.mp4", "resultado_moderacion": "rechazado", "procedencia": "otro aviso"},
    ]
    record = build_registry([row], [_feature(row["ruta_relativa"])], [], [], evidence)[0]
    assert record["resultado_tiktok"] == "desconocido"
    assert record["evidencia_duplicada"] is True
    copy = dict(record)
    copy["id_video"] = record["id_video"]
    assert "identificadores duplicados" in " ".join(audit_records([record, copy]))
    assert "evidencias duplicadas" in " ".join(audit_records([record]))


def test_incomplete_result_is_rejected_and_an_update_keeps_metrics():
    row = _inventory("FALSE")
    row["ruta_relativa"] = "FALSE/clip.mp4"
    incomplete = build_registry(
        [row],
        [_feature(row["ruta_relativa"])],
        [],
        [],
        [{"archivo": "clip.mp4", "resultado_moderacion": "sancionado"}],
    )[0]
    assert incomplete["resultado_tiktok"] == "desconocido"
    assert incomplete["riesgo_heuristico"]["riesgo_global_estimado"] == "46.95"
    with pytest.raises(ValueError, match="procedencia"):
        apply_tiktok_result(incomplete, {"resultado_tiktok": "sancionado", "fecha_resultado": "2026-10-22"})
    with pytest.raises(ValueError, match="métricas"):
        apply_tiktok_result(incomplete, {"resultado_tiktok": "rechazado", "riesgo_heuristico": {"riesgo_global_estimado": "0"}})
    updated = apply_tiktok_result(
        incomplete,
        {
            "resultado_tiktok": "rechazado",
            "procedencia": "aviso de TikTok",
            "fecha_resultado": "",
            "motivo_tiktok": "contenido estático",
        },
    )
    assert updated["resultado_tiktok"] == "rechazado"
    assert updated["fecha_resultado"] is None
    assert updated["motivo_tiktok"] == "contenido estático"
    assert updated["senales"] == incomplete["senales"]
    assert updated["riesgo_heuristico"] == incomplete["riesgo_heuristico"]
    assert updated["analisis"] == incomplete["analisis"]
    assert incomplete["resultado_tiktok"] == "desconocido"


def test_api_update_does_not_rewrite_historical_reports(client, tmp_path, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "EVAL_DIR", tmp_path)
    record = _one_record()
    write_registry(tmp_path, [record], predictor_status([record]))
    before = json.loads((tmp_path / "registro_moderacion.json").read_text(encoding="utf-8"))
    example = (PROJECT_ROOT / "ejemplos" / "informe_video_de_prueba.md").read_bytes()
    features = (PROJECT_ROOT / "evaluacion" / "video_features.csv").read_bytes()
    missing = client.put(
        "/api/dataset/acceptance/clip.mp4",
        json={"resultado_tiktok": "pendiente"},
    )
    assert missing.status_code == 422
    assert json.loads((tmp_path / "registro_moderacion.json").read_text(encoding="utf-8")) == before
    response = client.put(
        "/api/dataset/acceptance/clip.mp4",
        json={
            "resultado_tiktok": "sancionado",
            "procedencia": "aviso de TikTok",
            "fecha_resultado": None,
            "motivo_tiktok": "bucle",
        },
    )
    assert response.status_code == 200
    saved = json.loads((tmp_path / "registro_moderacion.json").read_text(encoding="utf-8"))["registros"][0]
    assert saved["resultado_tiktok"] == "sancionado"
    assert saved["fecha_resultado"] is None
    assert saved["senales"] == before["registros"][0]["senales"]
    assert saved["riesgo_heuristico"] == before["registros"][0]["riesgo_heuristico"]
    assert (PROJECT_ROOT / "ejemplos" / "informe_video_de_prueba.md").read_bytes() == example
    assert (PROJECT_ROOT / "evaluacion" / "video_features.csv").read_bytes() == features
    assert "51.32" in example.decode("utf-8")
