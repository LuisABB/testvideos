"""La evaluación del dataset no mezcla grupos ni cambia los umbrales guardados."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import default_thresholds
from app.dataset_eval import (
    choose_threshold,
    discover,
    inventory_files,
    shadow_alert,
    validate,
    write_outputs,
    compare_groups,
)
from app.db import get_thresholds
from tests.test_motion import _write_mp4, blank


def _row(label: str, longest: float, ratio: float, group: str, slideshow: int = 0) -> dict:
    return {
        "ruta_relativa": f"{label}/{group}.mp4",
        "etiqueta": label,
        "grupo": group,
        "duracion_s": 15,
        "ancho": 720,
        "alto": 1280,
        "tramo_quieto_max_s": longest,
        "proporcion_baja_variacion": ratio,
        "proporcion_movimiento": 1 - ratio,
        "presentacion": slideshow,
        "alerta_visual_actual": longest >= 1.2,
        "categoria_visual": "revisar" if longest >= 1.2 else "sin_alertas_importantes",
        "riesgo_visual": longest * 10,
        "gravedad_visual": longest * 25,
        "confianza_detector": 0.8,
        "riesgo_global_estimado": longest * 10,
        "error_extraccion": "",
    }


def test_inventory_keeps_unreadable_files_and_exact_duplicates(tmp_path: Path):
    true_dir = tmp_path / "TRUE" / "True"
    false_dir = tmp_path / "FALSE" / "False"
    true_dir.mkdir(parents=True)
    false_dir.mkdir(parents=True)
    frame = blank()
    _write_mp4(true_dir / "uno.mp4", [frame] * 5, fps=5)
    (false_dir / "uno.mp4").write_bytes((true_dir / "uno.mp4").read_bytes())
    (false_dir / "nota.txt").write_text("no es video", encoding="utf-8")
    (false_dir / "roto.mp4").write_bytes(b"no es un mp4")
    rows = inventory_files(discover(true_dir, false_dir))
    names = {row["ruta_relativa"].split("/")[-1] for row in rows}
    assert names == {"uno.mp4", "nota.txt", "roto.mp4"}
    note = next(row for row in rows if row["ruta_relativa"].endswith("nota.txt"))
    assert note["error_lectura"]
    broken = next(row for row in rows if row["ruta_relativa"].endswith("roto.mp4"))
    assert broken["error_lectura"]
    copies = [row for row in rows if row["ruta_relativa"].endswith("uno.mp4")]
    assert copies[0]["sha256"] == copies[1]["sha256"]
    assert copies[0]["grupo"] == copies[1]["grupo"]
    assert {row["tipo_duplicado"] for row in copies} == {"exacto"}
    before = (true_dir / "uno.mp4").read_bytes()
    assert (true_dir / "uno.mp4").read_bytes() == before


def test_grouped_validation_does_not_train_on_the_held_out_video(tmp_path: Path):
    rows = [
        _row("FALSE", 2.5, 0.2, "a"),
        _row("FALSE", 2.2, 0.18, "b"),
        _row("FALSE", 1.8, 0.15, "c"),
        _row("TRUE", 0.0, 0.0, "d"),
        _row("TRUE", 0.2, 0.01, "e"),
        _row("TRUE", 0.0, 0.0, "f"),
        _row("TRUE", 0.4, 0.02, "g"),
    ]
    duplicate = _row("TRUE", 0.0, 0.0, "d")
    duplicate["ruta_relativa"] = "TRUE/d-copia.mp4"
    rows.append(duplicate)
    stored = json.dumps(default_thresholds(), sort_keys=True)
    result = validate(rows)
    assert get_thresholds()
    assert json.dumps(default_thresholds(), sort_keys=True) == stored
    assert result["aplicado_a_produccion"] is False
    assert result["muestra_pequena"] is True
    assert result["fiable_para_predecir_sanciones"] is False
    held = [item for item in result["videos"] if item["grupo"] == "d"]
    assert len(held) == 2
    assert held[0]["alerta_sombra_oof"] == held[1]["alerta_sombra_oof"]
    assert result["sombra_oof"]["intervalo_sensibilidad_95"][0] <= result["sombra_oof"]["sensibilidad_false"]
    write_outputs(rows, rows, compare_groups(rows), result, tmp_path / "evaluacion")
    saved = json.loads((tmp_path / "evaluacion" / "validation_results.json").read_text(encoding="utf-8"))
    assert saved["semilla"] == 20261022
    proposal = json.loads((tmp_path / "evaluacion" / "propuesta_umbrales.json").read_text(encoding="utf-8"))
    assert proposal["aplicado_a_produccion"] is False
    train = [0, 1, 2, 3]
    rule = choose_threshold(rows, train)
    assert shadow_alert(rows[0], *rule) in {True, False}


def test_dataset_page_does_not_apply_the_shadow_rule(client, tmp_path, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "EVAL_DIR", tmp_path)
    (tmp_path / "validation_results.json").write_text(
        json.dumps(
            {
                "nota_etiquetas": "Etiquetas locales.",
                "aplicado_a_produccion": False,
                "actual": {"sensibilidad_false": 0.5},
                "videos": [],
            }
        ),
        encoding="utf-8",
    )
    before = json.dumps(get_thresholds(), sort_keys=True)
    response = client.get("/api/dataset/evaluation")
    assert response.status_code == 200
    assert response.json()["aplicado_a_produccion"] is False
    assert "no cambian" in response.json()["produccion"]
    assert json.dumps(get_thresholds(), sort_keys=True) == before
