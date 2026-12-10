"""La carpeta y la falta de un aviso no se convierten en una etiqueta de moderación."""

import json

from app.config import default_thresholds
from app.still_frame_experiment import (
    FEATURES,
    NEGATIVE,
    POSITIVE,
    UNKNOWN,
    confirm_written_violation,
    documented_outcome,
    leave_one_video_out,
    write_outputs,
)


def _row(identifier: str, label: str, quiet: float, alert: bool = False) -> dict:
    row = {feature: 0 for feature in FEATURES}
    row.update({
        "id_video": identifier,
        "archivo": f"{identifier}.mp4",
        "clase_objetivo": label,
        "tramo_quieto_max_s": quiet,
        "alerta_visual_actual": alert,
        "evidencia_temporal": {
            "tramo_quieto_max_s": quiet,
            "segmentos_estaticos": "frozen 1-2",
            "bucle_intervalo": "No disponible",
            "cortes_tiempos": "0.2-0.4",
            "proporcion_fotogramas_repetidos": 0,
        },
    })
    return row


def _case_a_report(**changes) -> dict:
    report = {
        "filename": "3c1930145fea878691cfb314e0231450.mp4",
        "global_risk_score": 18.88,
        "findings": [{"type": "end_card", "start_s": 12.521, "end_s": 14.19}],
    }
    report.update(changes)
    return report


def test_folder_and_missing_notice_stay_unknown():
    false_folder = documented_outcome("c93a4d5d192db4eb6a15a165cbc73c42.mp4")
    assert false_folder["clase_objetivo"] == UNKNOWN
    assert false_folder["fecha_decision"] is None
    assert false_folder["motivo_infraccion"] is None
    no_penalty = documented_outcome("53753fd2a49429666ca9aa2e2ec68243.mp4")
    assert no_penalty["clase_objetivo"] == UNKNOWN
    assert "no es una aceptación" in no_penalty["observacion"]
    assert documented_outcome("3c1930145fea878691cfb314e0231450.mp4")["clase_objetivo"] == UNKNOWN
    assert documented_outcome("87a92295413dc441eff85a33f4ef617f.mp4")["clase_objetivo"] == NEGATIVE
    assert documented_outcome("87a92295413dc441eff85a33f4ef617f.mp4")["fecha_decision"] is None


def test_only_the_matching_report_confirms_the_violation():
    assert confirm_written_violation(_case_a_report()) is True
    assert confirm_written_violation(_case_a_report(global_risk_score=46.95)) is False
    assert confirm_written_violation(_case_a_report(filename="otro.mp4")) is False
    confirmed = documented_outcome("3c1930145fea878691cfb314e0231450.mp4", _case_a_report())
    assert confirmed["clase_objetivo"] == POSITIVE
    assert confirmed["motivo_infraccion"] == "imágenes estáticas o fotogramas fijos"
    assert confirmed["penalizacion_puntos"] == -4
    assert confirmed["fecha_decision"] is None
    assert confirmed["aviso_verificado"] is False


def test_one_example_per_class_abstains_and_does_not_emit_a_probability():
    before = default_thresholds()
    rows = [
        _row("sancion", POSITIVE, 1.6, alert=True),
        _row("aceptado", NEGATIVE, 1.8, alert=True),
        _row("carpeta", UNKNOWN, 9, alert=True),
    ]
    study = leave_one_video_out(rows)
    assert study["validacion"]["abstenciones"] == 2
    assert study["validacion"]["sensibilidad"] is None
    assert study["validacion"]["especificidad"] is None
    assert study["validacion"]["precision"] is None
    assert study["errores"] == []
    assert study["muestra_probabilidad"] is False
    assert "probabilidad_sancion" not in json.dumps(study)
    assert default_thresholds() == before
    assert len(study["errores_referencia_detector"]) == 1
    assert study["errores_referencia_detector"][0]["tipo"] == "falso_positivo"
    assert study["errores_referencia_detector"][0]["segmentos_estaticos"] == "frozen 1-2"


def test_feature_rule_uses_only_the_training_videos():
    rows = [
        _row("v1", POSITIVE, 3),
        _row("v2", POSITIVE, 4),
        _row("a1", NEGATIVE, 0.2),
        _row("a2", NEGATIVE, 0.4),
    ]
    study = leave_one_video_out(rows)
    from app.still_frame_experiment import _fit_rule

    for prediction in study["predicciones"]:
        train = [row for row in rows if row["id_video"] != prediction["id_video"]]
        expected = _fit_rule(train)
        assert prediction["regla"]["feature"] == expected["feature"]
        assert prediction["regla"]["umbral"] == expected["umbral"]
        assert prediction["regla"]["direccion"] == expected["direccion"]
        assert all(row["id_video"] != prediction["id_video"] for row in train)


def test_new_files_do_not_replace_historical_results(tmp_path):
    historical = tmp_path / "validation_results.json"
    historical.write_text('{"riesgo": 51.32}\n', encoding="utf-8")
    before = historical.read_bytes()
    labels = {
        "videos_en_disco": 2,
        "conteos": {POSITIVE: 1, NEGATIVE: 1, UNKNOWN: 0},
        "nota_evidencia": "Prueba.",
        "registros": [],
    }
    study = leave_one_video_out([
        _row("sancion", POSITIVE, 1, alert=True),
        _row("aceptado", NEGATIVE, 2, alert=False),
    ])
    write_outputs(tmp_path, labels, study)
    assert historical.read_bytes() == before
    saved = json.loads((tmp_path / "matriz_still_frame.json").read_text(encoding="utf-8"))
    assert saved["muestra_probabilidad"] is False
    text = (tmp_path / "predictor_experimental_still_frame.md").read_text(encoding="utf-8")
    assert "no es una probabilidad de sanción" in text
    assert "probabilidad_sancion" not in text
