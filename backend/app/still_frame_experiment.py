"""Predictor experimental de Still Frame Content.

La clase positiva es una infracción confirmada con evidencia propia.
La carpeta TRUE/FALSE no es esa evidencia. Un video sin aviso conocido
no cuenta como aceptación. No se ajustan los umbrales de producción
y no se publica una probabilidad de sanción.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from app.config import default_thresholds
from app.dataset_eval import _wilson
from app.version import DETECTOR_VERSION

POSITIVE = "infraccion_confirmada"
NEGATIVE = "aceptado_sin_infraccion_observada"
UNKNOWN = "desconocido"
LABELED = {POSITIVE, NEGATIVE}
FEATURES = (
    "tramo_quieto_max_s",
    "proporcion_baja_variacion",
    "proporcion_fotogramas_repetidos",
    "bucle",
    "transiciones",
    "cortes_s",
    "segmentos_congelados",
    "segmentos_casi_estaticos",
    "negro_s",
    "zoom_s",
    "cambios_centro",
)
OUTPUT_NAMES = (
    "etiquetas_still_frame.json",
    "predictor_experimental_still_frame.md",
    "predicciones_still_frame.csv",
    "errores_still_frame.csv",
    "matriz_still_frame.json",
)
PROTECTED_NAMES = (
    "validation_results.json",
    "confusion_matrix.csv",
    "dataset_analysis.md",
    "video_features.csv",
    "dataset_inventory.csv",
    "propuesta_umbrales.json",
    "registro_moderacion.json",
    "estado_predictor.json",
    "indice_senales_visuales.csv",
    "moderacion_documentada.json",
)

# El informe f67f80dbd3d7 midió 18.88 y una pantalla final de 12.521 a 14.19 s.
# El usuario describió ese caso como sanción de -4 puntos por fotogramas fijos.
CASE_A_FILENAME = "3c1930145fea878691cfb314e0231450.mp4"
CASE_A_SCORE = 18.88
CASE_A_START = 12.521
CASE_A_END = 14.19
ACCEPTED_FILENAME = "87a92295413dc441eff85a33f4ef617f.mp4"
NO_PENALTY_FILENAME = "53753fd2a49429666ca9aa2e2ec68243.mp4"


def confirm_written_violation(report: dict | None) -> bool:
    if not report or report.get("filename") != CASE_A_FILENAME:
        return False
    score = report.get("global_risk_score")
    if score is None or abs(float(score) - CASE_A_SCORE) > 0.05:
        return False
    ends = [item for item in report.get("findings") or [] if item.get("type") == "end_card"]
    if len(ends) != 1:
        return False
    start = ends[0].get("start_s")
    end = ends[0].get("end_s")
    if start is None or end is None:
        return False
    return abs(float(start) - CASE_A_START) <= 0.02 and abs(float(end) - CASE_A_END) <= 0.02


def documented_outcome(filename: str, report: dict | None = None) -> dict:
    """Solo entran resultados que se pueden verificar. La carpeta no cuenta."""
    base = {
        "clase_objetivo": UNKNOWN,
        "procedencia": None,
        "motivo_infraccion": None,
        "fecha_decision": None,
        "penalizacion_puntos": None,
        "aviso_verificado": False,
        "observacion": None,
    }
    if filename == CASE_A_FILENAME and confirm_written_violation(report):
        return {
            **base,
            "clase_objetivo": POSITIVE,
            "procedencia": "indicado por el usuario",
            "motivo_infraccion": "imágenes estáticas o fotogramas fijos",
            "penalizacion_puntos": -4,
            "observacion": (
                "Coincide con el informe f67f80dbd3d7: riesgo global 18.88 y pantalla final "
                "de 12.521 a 14.19 s. No hay fecha del aviso ni captura verificable en este equipo. "
                "El usuario identifica este tipo de aviso como Still Frame Content."
            ),
        }
    if filename == ACCEPTED_FILENAME:
        return {
            **base,
            "clase_objetivo": NEGATIVE,
            "procedencia": "indicado por el usuario",
            "observacion": "Aceptación indicada por el usuario. La fecha de la decisión no está documentada.",
        }
    if filename == NO_PENALTY_FILENAME:
        return {
            **base,
            "procedencia": "indicado por el usuario",
            "observacion": (
                "El usuario indicó que TikTok no lo penalizó y el informe 1e1d56fe49ad "
                "mide 13.189 s de movimiento y riesgo global 2.94. Eso no es una aceptación confirmada."
            ),
        }
    return base


def leave_one_video_out(rows: list[dict]) -> dict:
    labeled = [row for row in rows if row.get("clase_objetivo") in LABELED]
    predictions = []
    for test in labeled:
        train = [row for row in labeled if row.get("id_video") != test.get("id_video")]
        if any(row.get("id_video") == test.get("id_video") for row in train):
            raise RuntimeError("El video de prueba quedó en el entrenamiento.")
        if len(train) != len(labeled) - 1:
            raise RuntimeError("La partición no dejó fuera un solo video.")
        rule = _fit_rule(train)
        alert = None if rule["estado"] == "abstencion" else _apply(rule, test)
        predictions.append({
            "id_video": test.get("id_video"),
            "archivo": test.get("archivo"),
            "clase_objetivo": test["clase_objetivo"],
            "prediccion_alerta": alert,
            "regla": rule,
            "evidencia_temporal": test.get("evidencia_temporal") or {},
        })
    return {
        "nombre": "predictor experimental",
        "detector_version_referencia": DETECTOR_VERSION,
        "umbrales_produccion_modificados": False,
        "muestra_probabilidad": False,
        "n_etiquetados": len(labeled),
        "n_desconocidos": sum(row.get("clase_objetivo") == UNKNOWN for row in rows),
        "validacion": _metrics(predictions),
        "referencia_detector": _metrics(_production_pairs(labeled)),
        "predicciones": predictions,
        "errores": _errors(predictions),
        "errores_referencia_detector": _errors(_production_pairs(labeled)),
        "descripcion": _describe(rows),
    }


def _fit_rule(train: list[dict]) -> dict:
    classes = {row.get("clase_objetivo") for row in train}
    if classes != LABELED:
        return {
            "estado": "abstencion",
            "motivo": "El entrenamiento no tiene una infracción confirmada y una aceptación confirmada.",
            "feature": None,
            "direccion": None,
            "umbral": None,
        }
    best = None
    for feature in FEATURES:
        for direction in ("ge", "le"):
            ranked = _best_threshold(train, feature, direction)
            if ranked is None:
                continue
            candidate = {"estado": "ajustada_en_entrenamiento", "feature": feature, "direccion": direction, **ranked}
            if best is None or (candidate["youden"], candidate["especificidad"]) > (best["youden"], best["especificidad"]):
                best = candidate
    if best is None:
        return {
            "estado": "abstencion",
            "motivo": "Ninguna señal del entrenamiento separa las dos clases.",
            "feature": None,
            "direccion": None,
            "umbral": None,
        }
    return best


def _best_threshold(train: list[dict], feature: str, direction: str) -> dict | None:
    usable = [(row, _number(row.get(feature))) for row in train]
    usable = [(row, value) for row, value in usable if value is not None]
    labels = {row["clase_objetivo"] for row, _value in usable}
    if labels != LABELED:
        return None
    best = None
    for _row, threshold in usable:
        alerts = [_passes(value, direction, threshold) for _item, value in usable]
        observed = [item["clase_objetivo"] == POSITIVE for item, _value in usable]
        score = _youden(observed, alerts)
        if score is None:
            continue
        youden, specificity = score
        if best is None or (youden, specificity) > (best["youden"], best["especificidad"]):
            best = {"umbral": threshold, "youden": round(youden, 4), "especificidad": round(specificity, 4)}
    return best


def _apply(rule: dict, row: dict) -> bool | None:
    value = _number(row.get(rule["feature"]))
    if value is None:
        return None
    return _passes(value, rule["direccion"], rule["umbral"])


def _passes(value: float, direction: str, threshold: float) -> bool:
    if direction == "ge":
        return value >= threshold
    if direction == "le":
        return value <= threshold
    raise ValueError("Dirección de umbral desconocida.")


def _youden(observed: list[bool], alerts: list[bool]) -> tuple[float, float] | None:
    positive = sum(observed)
    negative = len(observed) - positive
    if positive == 0 or negative == 0:
        return None
    true_positive = sum(label and alert for label, alert in zip(observed, alerts, strict=True))
    true_negative = sum((not label) and (not alert) for label, alert in zip(observed, alerts, strict=True))
    sensitivity = true_positive / positive
    specificity = true_negative / negative
    return sensitivity + specificity - 1, specificity


def _production_pairs(labeled: list[dict]) -> list[dict]:
    pairs = []
    for row in labeled:
        pairs.append({
            "id_video": row.get("id_video"),
            "archivo": row.get("archivo"),
            "clase_objetivo": row["clase_objetivo"],
            "prediccion_alerta": bool(row.get("alerta_visual_actual")),
            "regla": {"estado": "detector_2.0.0_sin_reajuste", "feature": "alerta_visual_actual"},
            "evidencia_temporal": row.get("evidencia_temporal") or {},
        })
    return pairs


def _metrics(predictions: list[dict]) -> dict:
    decided = [item for item in predictions if item["prediccion_alerta"] is not None]
    abstentions = len(predictions) - len(decided)
    true_positive = sum(item["clase_objetivo"] == POSITIVE and item["prediccion_alerta"] for item in decided)
    false_negative = sum(item["clase_objetivo"] == POSITIVE and not item["prediccion_alerta"] for item in decided)
    false_positive = sum(item["clase_objetivo"] == NEGATIVE and item["prediccion_alerta"] for item in decided)
    true_negative = sum(item["clase_objetivo"] == NEGATIVE and not item["prediccion_alerta"] for item in decided)
    sensitivity_n = true_positive + false_negative
    specificity_n = true_negative + false_positive
    precision_n = true_positive + false_positive
    return {
        "n_predichos": len(decided),
        "abstenciones": abstentions,
        "sensibilidad": _rate(true_positive, sensitivity_n),
        "especificidad": _rate(true_negative, specificity_n),
        "precision": _rate(true_positive, precision_n),
        "intervalo_sensibilidad_95": _wilson(true_positive, sensitivity_n),
        "intervalo_especificidad_95": _wilson(true_negative, specificity_n),
        "intervalo_precision_95": _wilson(true_positive, precision_n),
        "matriz": {
            "infraccion_confirmada_alerta": true_positive,
            "infraccion_confirmada_sin_alerta": false_negative,
            "aceptado_alerta": false_positive,
            "aceptado_sin_alerta": true_negative,
        },
    }


def _errors(predictions: list[dict]) -> list[dict]:
    rows = []
    for item in predictions:
        alert = item["prediccion_alerta"]
        if alert is None:
            continue
        kind = None
        if item["clase_objetivo"] == POSITIVE and not alert:
            kind = "falso_negativo"
        elif item["clase_objetivo"] == NEGATIVE and alert:
            kind = "falso_positivo"
        if kind:
            rows.append({
                "tipo": kind,
                "archivo": item.get("archivo"),
                "id_video": item.get("id_video"),
                "clase_objetivo": item["clase_objetivo"],
                "regla": item.get("regla", {}).get("estado"),
                **(item.get("evidencia_temporal") or {}),
            })
    return rows


def _describe(rows: list[dict]) -> list[dict]:
    described = []
    for feature in FEATURES:
        entry = {"variable": feature}
        for label in (POSITIVE, NEGATIVE, UNKNOWN):
            values = [_number(row.get(feature)) for row in rows if row.get("clase_objetivo") == label]
            values = [value for value in values if value is not None]
            entry[label] = {
                "n": len(values),
                "min": min(values) if values else None,
                "max": max(values) if values else None,
            }
        described.append(entry)
    return described


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 4)


def _number(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def assert_production_unchanged(before: dict) -> None:
    if default_thresholds() != before:
        raise RuntimeError("El experimento cambió los umbrales de producción.")


def write_outputs(directory: Path, labels: dict, study: dict) -> None:
    unknown = set(OUTPUT_NAMES).intersection(PROTECTED_NAMES)
    if unknown:
        raise RuntimeError("Un archivo nuevo pisa un resultado histórico.")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "etiquetas_still_frame.json").write_text(
        json.dumps(labels, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (directory / "matriz_still_frame.json").write_text(
        json.dumps(
            {
                "nombre": study["nombre"],
                "muestra_probabilidad": False,
                "validacion": study["validacion"],
                "referencia_detector": study["referencia_detector"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _write_csv(directory / "predicciones_still_frame.csv", study["predicciones"])
    _write_csv(directory / "errores_still_frame.csv", study["errores"] + [
        {**row, "tipo": f"referencia_detector_{row['tipo']}"} for row in study["errores_referencia_detector"]
    ])
    (directory / "predictor_experimental_still_frame.md").write_text(render_report(labels, study), encoding="utf-8")


def render_report(labels: dict, study: dict) -> str:
    validation = study["validacion"]
    reference = study["referencia_detector"]
    lines = [
        "# Predictor experimental de Still Frame Content",
        "",
        "Este resultado no sustituye al detector 2.0.0 y no es una probabilidad de sanción.",
        "La clase positiva es la infracción confirmada. La aceptación confirmada es la clase negativa.",
        "Un video sin aviso conocido permanece desconocido y no entra en las tasas.",
        "",
        f"Videos en disco: {labels['videos_en_disco']}. El encargo menciona 19; no hay un decimonoveno archivo.",
        f"Infracciones confirmadas: {labels['conteos'][POSITIVE]}. Aceptados sin infracción observada: {labels['conteos'][NEGATIVE]}. Desconocidos: {labels['conteos'][UNKNOWN]}.",
        "",
        labels["nota_evidencia"],
        "",
        "## Validación cruzada, un video fuera",
        "",
        "Cada regla se elige solo con el resto de videos etiquetados. Con una sola infracción y una sola aceptación, el entrenamiento de cada partición tiene una clase. La regla se abstiene.",
        "",
        f"Predichos: {validation['n_predichos']}. Abstenciones: {validation['abstenciones']}.",
        f"Sensibilidad: {_show(validation['sensibilidad'])}. Intervalo 95 %: {_show(validation['intervalo_sensibilidad_95'])}.",
        f"Especificidad: {_show(validation['especificidad'])}. Intervalo 95 %: {_show(validation['intervalo_especificidad_95'])}.",
        f"Precisión: {_show(validation['precision'])}. Intervalo 95 %: {_show(validation['intervalo_precision_95'])}.",
        f"Matriz: {json.dumps(validation['matriz'], ensure_ascii=False)}.",
        "",
        "No hay falsos positivos ni falsos negativos del predictor experimental: no emitió alertas.",
        "",
        "## Referencia del detector 2.0.0",
        "",
        "La alerta visual ya guardada no se reajustó con estas etiquetas. Sirve de comparación y no es el predictor experimental.",
        "",
        f"Sensibilidad: {_show(reference['sensibilidad'])} (intervalo 95 % {_show(reference['intervalo_sensibilidad_95'])}). "
        f"Especificidad: {_show(reference['especificidad'])} (intervalo 95 % {_show(reference['intervalo_especificidad_95'])}). "
        f"Precisión: {_show(reference['precision'])} (intervalo 95 % {_show(reference['intervalo_precision_95'])}).",
        f"Matriz: {json.dumps(reference['matriz'], ensure_ascii=False)}.",
        "",
        "### Errores de esa referencia y su evidencia temporal",
        "",
    ]
    if not study["errores_referencia_detector"]:
        lines.append("La referencia no produjo falsos positivos ni falsos negativos en los videos etiquetados.")
    for error in study["errores_referencia_detector"]:
        lines.append(
            f"- {error['tipo']}: `{error.get('archivo')}`. "
            f"Tramo quieto {error.get('tramo_quieto_max_s')} s. "
            f"Segmentos estáticos: {error.get('segmentos_estaticos') or 'No disponible'}. "
            f"Bucle: {error.get('bucle_intervalo') or 'No disponible'}. "
            f"Cortes: {error.get('cortes_tiempos') or 'No disponible'}."
        )
    lines.extend(["", "## Señales observadas", ""])
    lines.append("Una diferencia entre dos videos no muestra que la señal cause la infracción.")
    for item in study["descripcion"]:
        positive = item[POSITIVE]
        negative = item[NEGATIVE]
        unknown = item[UNKNOWN]
        lines.append(
            f"- {item['variable']}: infracción confirmada {positive['min']}–{positive['max']} (n={positive['n']}); "
            f"aceptación confirmada {negative['min']}–{negative['max']} (n={negative['n']}); "
            f"desconocidos {unknown['min']}–{unknown['max']} (n={unknown['n']})."
        )
    lines.extend([
        "",
        "## Qué falta para una validación externa",
        "",
        "Hacen falta avisos de TikTok asociados a cada archivo, con fecha y motivo, de videos que no se usaron para elegir esta lectura.",
        "También hacen falta aceptaciones confirmadas, no solo la ausencia de un aviso.",
        "Con un caso confirmado de cada clase, la evaluación no es estable: cualquier video nuevo puede cambiarla por completo.",
        "",
    ])
    return "\n".join(lines)


def _show(value) -> str:
    if value is None:
        return "no estimable"
    return str(value)


def _write_csv(path: Path, rows: list[dict]) -> None:
    columns = [
        "tipo",
        "archivo",
        "id_video",
        "clase_objetivo",
        "prediccion_alerta",
        "regla",
        "tramo_quieto_max_s",
        "segmentos_estaticos",
        "bucle_intervalo",
        "cortes_tiempos",
        "proporcion_fotogramas_repetidos",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = dict(row)
            evidence = row.get("evidencia_temporal") or {}
            flat.update(evidence)
            rule = row.get("regla")
            if isinstance(rule, dict):
                flat["regla"] = rule.get("estado")
            writer.writerow(flat)
