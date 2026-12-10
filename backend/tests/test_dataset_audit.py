"""La auditoría conserva la etiqueta de carpeta y no inventa datos ausentes."""

from pathlib import Path

from app.config import PROJECT_ROOT
from app.dataset_audit import MISSING, audit_rows, comparison_rows, segment_fields, write_audit


def _feature(label: str, name: str, **extra) -> dict:
    row = {
        "ruta_relativa": f"{label}/True/{name}.mp4" if label == "TRUE" else f"{label}/False/{name}.mp4",
        "etiqueta": label,
        "tramo_quieto_max_s": 0,
        "proporcion_baja_variacion": 0,
        "segmentos_congelados": 0,
        "segmentos_casi_estaticos": 0,
        "transiciones": 1,
        "cortes_s": 0.2,
        "proporcion_fotogramas_repetidos": 0,
        "bucle": 0,
        "negro_s": 0,
        "zoom_s": 0,
        "presentacion": 0,
        "cambios_centro": 0,
        "errores_texto": 0,
        "afirmaciones": 0,
        "texto_ocr": "",
        "tiene_audio": 1,
        "silencio_s": 0,
        "riesgo_global_estimado": 1,
        "riesgo_visual": 1,
        "gravedad_visual": 0,
        "confianza_detector": 0.8,
        "categoria_visual": "sin_alertas_importantes",
        "alerta_visual_actual": False,
        "alerta_sombra_oof": False,
        "error_extraccion": "",
    }
    row.update(extra)
    return row


def test_original_labels_and_missing_fields_stay_explicit(tmp_path: Path):
    features = [_feature("TRUE", "aaaa"), _feature("FALSE", "bbbb", bucle=1, alerta_visual_actual=True)]
    inventory = [
        {"ruta_relativa": features[0]["ruta_relativa"], "duracion_s": 15, "ancho": 576, "alto": 766, "fps": 24, "relacion_aspecto": "288:383"},
        {"ruta_relativa": features[1]["ruta_relativa"], "duracion_s": 15, "ancho": "", "alto": "", "fps": "", "relacion_aspecto": ""},
    ]
    rows = audit_rows(features, inventory, {features[0]["ruta_relativa"]: segment_fields(None)})
    assert [row["etiqueta_carpeta"] for row in rows] == ["TRUE", "FALSE"]
    assert len(rows) == len(features)
    assert rows[0]["segmentos_estaticos_tiempos"] == MISSING
    assert rows[0]["transcripcion"] == MISSING
    assert rows[1]["resolucion"] == MISSING
    assert rows[1]["alerta_marco"] == "alerta"
    comparison = comparison_rows(features)
    loop = next(item for item in comparison if item["patron"] == "bucle_medido")
    assert loop["true_con_patron"] + loop["true_sin_patron"] == 1
    assert loop["false_con_patron"] + loop["false_sin_patron"] == 1
    original = tmp_path / "clip.mp4"
    original.write_bytes(b"original")
    before = original.read_bytes()
    write_audit(tmp_path / "evaluacion", rows, comparison, features)
    assert original.read_bytes() == before
    assert (tmp_path / "evaluacion" / "auditoria_individual.csv").is_file()
    assert (tmp_path / "evaluacion" / "recomendaciones_detector.md").read_text(encoding="utf-8").startswith("# Recomendaciones")


def test_saved_audit_includes_every_readable_video_and_keeps_folder_labels():
    from app.dataset_audit import read_csv
    from app.dataset_eval import EVAL_DIR

    features = read_csv(EVAL_DIR / "video_features.csv")
    audit = read_csv(EVAL_DIR / "auditoria_individual.csv")
    usable = [row for row in features if not row.get("error_extraccion")]
    assert len(usable) == 18
    assert len(audit) == len(usable)
    assert {row["ruta_relativa"]: row["etiqueta"] for row in usable} == {
        row["ruta_relativa"]: row["etiqueta_carpeta"] for row in audit
    }
    assert all(row["transcripcion"] == "No disponible" for row in audit)
    text = (EVAL_DIR / "auditoria_dataset.md").read_text(encoding="utf-8")
    assert "0.8" in text
    assert "clase positiva" in text


def test_historical_example_report_is_still_present():
    report = PROJECT_ROOT / "ejemplos" / "informe_video_de_prueba.md"
    assert report.is_file()
    assert "51.32" in report.read_text(encoding="utf-8")
