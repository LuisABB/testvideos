"""La comparación experimental no mueve producción ni reinterpreta las carpetas."""

import csv
import hashlib
from pathlib import Path

from app.config import PROJECT_ROOT, default_thresholds
from app.dataset_eval import EVAL_DIR
from app.signal_study import MISSING, leave_one_out, load_rows, write_study


def _row(label: str, name: str, quiet: float, loop: float, alert: bool) -> dict:
    return {
        "ruta_relativa": f"{label}/{name}.mp4",
        "etiqueta": label,
        "tramo_quieto_max_s": quiet,
        "proporcion_baja_variacion": 0.1,
        "proporcion_fotogramas_repetidos": 0.0,
        "bucle": loop,
        "transiciones": 2,
        "cambios_centro": 0,
        "alerta_visual_actual": alert,
        "riesgo_global_estimado": 1,
        "gravedad_visual": 0,
        "suma_componentes": 0,
        "error_extraccion": "",
        "texto_ocr": "",
    }


def test_leave_one_out_keeps_the_accepted_video_out_of_training():
    rows = [
        _row("TRUE", "a", 0.2, 0, False),
        _row("TRUE", "b", 0.4, 0, False),
        _row("FALSE", "c", 0.1, 1, True),
        _row("FALSE", "d", 0.1, 1, True),
        _row("TRUE", "aceptado", 1.878, 0, True),
    ]
    rows[-1]["riesgo_global_estimado"] = 46.95
    study = leave_one_out(rows, rows[-1]["ruta_relativa"])
    assert rows[-1]["ruta_relativa"] not in study["pool_ids"]
    for fold in study["folds"]:
        assert fold["test"]["ruta_relativa"] not in fold["train_ids"]
        assert rows[-1]["ruta_relativa"] not in fold["train_ids"]


def test_missing_values_stay_missing_and_labels_are_kept(tmp_path: Path):
    features = tmp_path / "video_features.csv"
    fieldnames = list(_row("TRUE", "a", 0, 0, False).keys())
    rows = [
        _row("TRUE", "a", 0.2, 0, False),
        _row("TRUE", "b", 0.4, 0, False),
        _row("FALSE", "c", 0.1, 1, True),
        _row("FALSE", "d", 0.1, 1, True),
    ]
    rows[0]["tramo_quieto_max_s"] = ""
    _write(features, rows, fieldnames)
    confusion = tmp_path / "confusion_matrix.csv"
    with confusion.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["detector", "etiqueta_observada", "prediccion", "casos"])
        writer.writerow(["actual", "FALSE", "alerta", 2])
        writer.writerow(["actual", "FALSE", "sin_alerta", 0])
        writer.writerow(["actual", "TRUE", "alerta", 0])
        writer.writerow(["actual", "TRUE", "sin_alerta", 2])
    validation = tmp_path / "validation_results.json"
    validation.write_text(
        '{"actual": {"sensibilidad_false": 1.0, "especificidad_true": 1.0, "precision_alertas": 1.0, "falsos_positivos": 0, "falsos_negativos": 0}}',
        encoding="utf-8",
    )
    before = default_thresholds()
    output = tmp_path / "salida"
    write_study(output, features, confusion, validation, None)
    assert default_thresholds() == before
    loaded = load_rows(features)
    assert [row["etiqueta"] for row in loaded] == ["TRUE", "TRUE", "FALSE", "FALSE"]
    text = (output / "comparacion_caracteristicas.md").read_text(encoding="utf-8")
    assert "Ausentes TRUE 1" in text
    models = list(csv.DictReader((output / "resultados_modelos.csv").open(encoding="utf-8")))
    external = [row for row in models if row["conjunto"] == "caso_aceptado_externo"]
    assert external == []
    assert all(row["clase_positiva"] == "carpeta FALSE" for row in models)
    assert not (output / "validation_results.json").exists()


def test_zero_denominator_is_not_reported_as_zero(tmp_path: Path):
    features = tmp_path / "video_features.csv"
    rows = [_row("TRUE", "solo", 1.878, 0, True)]
    rows[0]["riesgo_global_estimado"] = 46.95
    rows[0]["suma_componentes"] = 27.21
    rows[0]["gravedad_visual"] = 46.95
    _write(features, rows, list(rows[0].keys()))
    confusion = tmp_path / "confusion_matrix.csv"
    with confusion.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["detector", "etiqueta_observada", "prediccion", "casos"])
        writer.writerow(["actual", "FALSE", "alerta", 0])
        writer.writerow(["actual", "FALSE", "sin_alerta", 0])
        writer.writerow(["actual", "TRUE", "alerta", 1])
        writer.writerow(["actual", "TRUE", "sin_alerta", 0])
    validation = tmp_path / "validation_results.json"
    validation.write_text(
        '{"actual": {"sensibilidad_false": null, "especificidad_true": 0.0, "precision_alertas": 0.0, "falsos_positivos": 1, "falsos_negativos": 0}}',
        encoding="utf-8",
    )
    write_study(tmp_path / "salida", features, confusion, validation, None)
    models = list(csv.DictReader((tmp_path / "salida" / "resultados_modelos.csv").open(encoding="utf-8")))
    audit = next(row for row in models if row["conjunto"] == "auditoria_18")
    assert audit["sensibilidad"] == MISSING
    errors = list(csv.DictReader((tmp_path / "salida" / "analisis_errores_por_video.csv").open(encoding="utf-8")))
    assert errors[0]["etiqueta_carpeta"] == "TRUE"
    assert errors[0]["resultado_tiktok"] == "aceptado"


def test_real_study_matches_history_and_leaves_it_untouched(tmp_path: Path):
    historical = [
        EVAL_DIR / "validation_results.json",
        EVAL_DIR / "confusion_matrix.csv",
        EVAL_DIR / "dataset_analysis.md",
        EVAL_DIR / "video_features.csv",
        PROJECT_ROOT / "ejemplos" / "informe_video_de_prueba.md",
    ]
    before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in historical}
    thresholds = default_thresholds()
    result = write_study(
        tmp_path,
        EVAL_DIR / "video_features.csv",
        EVAL_DIR / "confusion_matrix.csv",
        EVAL_DIR / "validation_results.json",
        EVAL_DIR / "auditoria_individual.csv",
    )
    assert result["verificacion"]["coincide"] is True
    assert result["filas"] == 18
    assert result["aceptado"].endswith("87a92295413dc441eff85a33f4ef617f.mp4")
    assert default_thresholds() == thresholds
    assert before == {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in historical}
    plan = (tmp_path / "plan_validacion_externa.md").read_text(encoding="utf-8")
    assert "46,95" in plan or "46.95" in plan
    assert "sat_hold_s" in plan


def _write(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
