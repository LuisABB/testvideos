"""Comparación experimental de señales. No cambia el detector ni los umbrales.

La clase positiva de las tasas es la etiqueta de carpeta FALSE. Esa clase
sirve para ver si una regla separa las carpetas. No es un resultado de
moderación ni una sanción de TikTok.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from app.config import default_thresholds
from app.dataset_eval import EVAL_DIR, _metric_block, _numbers, _summary
from app.version import DETECTOR_VERSION

MISSING = "No disponible"
POSITIVE = "FALSE"
ACCEPTED_QUIET_S = 1.878
ACCEPTED_RISK = 46.95
SAT_HOLD_S = 4.0
FEATURES = (
    "tramo_quieto_max_s",
    "proporcion_baja_variacion",
    "proporcion_fotogramas_repetidos",
    "bucle",
    "transiciones",
    "cambios_centro",
)
OUTPUT_NAMES = (
    "comparacion_caracteristicas.md",
    "resultados_modelos.csv",
    "analisis_errores_por_video.csv",
    "plan_validacion_externa.md",
)


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [row for row in csv.DictReader(handle) if not row.get("error_extraccion")]


def verify_sources(features: list[dict], confusion_path: Path, validation_path: Path) -> dict:
    pairs = [(row["etiqueta"], _truthy(row.get("alerta_visual_actual"))) for row in features]
    block = _metric_block(pairs)
    confusion = list(csv.DictReader(confusion_path.open(encoding="utf-8")))
    actual = [row for row in confusion if row["detector"] == "actual"]
    expected = {
        ("FALSE", "alerta"): block["matriz"]["FALSE_alerta"],
        ("FALSE", "sin_alerta"): block["matriz"]["FALSE_sin_alerta"],
        ("TRUE", "alerta"): block["matriz"]["TRUE_alerta"],
        ("TRUE", "sin_alerta"): block["matriz"]["TRUE_sin_alerta"],
    }
    observed = {(row["etiqueta_observada"], row["prediccion"]): int(row["casos"]) for row in actual}
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    saved = validation["actual"]
    mismatches = []
    if observed != expected:
        mismatches.append(f"confusion_matrix.csv {observed} distinto de video_features.csv {expected}")
    for key in ("sensibilidad_false", "especificidad_true", "precision_alertas", "falsos_positivos", "falsos_negativos"):
        if saved.get(key) != block[key]:
            mismatches.append(f"validation_results.json {key}={saved.get(key)} y el recálculo es {block[key]}")
    return {"coincide": not mismatches, "diferencias": mismatches, "recalculado": block}


def find_accepted_case(rows: list[dict]) -> dict | None:
    matches = [
        row
        for row in rows
        if abs(_float(row.get("tramo_quieto_max_s")) - ACCEPTED_QUIET_S) < 0.01
        and abs(_float(row.get("riesgo_global_estimado")) - ACCEPTED_RISK) < 0.01
    ]
    if len(matches) != 1:
        return None
    return matches[0]


def feature_table(rows: list[dict]) -> list[dict]:
    table = []
    for name in FEATURES + ("gravedad_visual", "riesgo_visual", "negro_s", "zoom_s", "cortes_s"):
        for label in ("TRUE", "FALSE"):
            values = _numbers([row for row in rows if row.get("etiqueta") == label], name)
            summary = _summary(values)
            table.append({"variable": name, "etiqueta_carpeta": label, **summary, "ausentes": _missing_count(rows, label, name)})
    return table


def leave_one_out(rows: list[dict], accepted_id: str | None) -> dict:
    pool = [row for row in rows if row["ruta_relativa"] != accepted_id]
    folds = []
    for test in pool:
        train = [row for row in pool if row["ruta_relativa"] != test["ruta_relativa"]]
        if any(row["ruta_relativa"] == test["ruta_relativa"] for row in train):
            raise RuntimeError("El video de prueba quedó en el entrenamiento.")
        if accepted_id and any(row["ruta_relativa"] == accepted_id for row in train + [test]):
            raise RuntimeError("El caso aceptado entró en la validación cruzada.")
        folds.append({"test": test, "train": train, "train_ids": [row["ruta_relativa"] for row in train]})
    predictions = {name: [] for name in _model_names()}
    choices = []
    study_rules = []
    for fold in folds:
        fitted = _fit_all(fold["train"])
        choices.append(fitted["mejor_senal_en_entrenamiento"]["feature"])
        study_rules.append(
            {
                "quieto": _rule_label(fitted["umbral_tramo_quieto_max_s"]),
                "bucle": _rule_label(fitted["umbral_bucle"]),
            }
        )
        label = fold["test"]["etiqueta"]
        for name, model in fitted.items():
            alert = _apply(model, fold["test"])
            predictions[name].append((label, alert, fold["test"], model))
    return {
        "folds": folds,
        "predictions": predictions,
        "choices": choices,
        "rules": study_rules,
        "pool_ids": [row["ruta_relativa"] for row in pool],
    }


def external_predictions(rows: list[dict], accepted: dict) -> dict[str, bool]:
    train = [row for row in rows if row["ruta_relativa"] != accepted["ruta_relativa"]]
    if any(row["ruta_relativa"] == accepted["ruta_relativa"] for row in train):
        raise RuntimeError("El caso aceptado se usó para ajustar un modelo.")
    fitted = _fit_all(train)
    return {name: _apply(model, accepted) for name, model in fitted.items()}


def write_study(directory: Path, features_path: Path, confusion_path: Path, validation_path: Path, audit_path: Path | None = None) -> dict:
    before = default_thresholds()
    rows = load_rows(features_path)
    check = verify_sources(rows, confusion_path, validation_path)
    if not check["coincide"]:
        raise RuntimeError("Las métricas no coinciden con los archivos fuente: " + "; ".join(check["diferencias"]))
    accepted = find_accepted_case(rows)
    accepted_id = accepted["ruta_relativa"] if accepted else None
    study = leave_one_out(rows, accepted_id)
    external = external_predictions(rows, accepted) if accepted else {}
    audit = _audit_index(audit_path)
    directory.mkdir(parents=True, exist_ok=True)
    _write_models(directory / "resultados_modelos.csv", rows, study, external, accepted)
    _write_errors(directory / "analisis_errores_por_video.csv", rows, study, external, accepted, audit)
    (directory / "comparacion_caracteristicas.md").write_text(_features_md(rows, check, accepted), encoding="utf-8")
    (directory / "plan_validacion_externa.md").write_text(_plan_md(rows, study, external, accepted, check), encoding="utf-8")
    if default_thresholds() != before:
        raise RuntimeError("La comparación cambió los umbrales de producción.")
    return {"filas": len(rows), "aceptado": accepted_id, "verificacion": check}


def _model_names() -> list[str]:
    return [
        "detector_2.0.0",
        *[f"umbral_{name}" for name in FEATURES],
        "regla_bucle_o_quieto",
        "logistica_seis_senales",
        "mejor_senal_en_entrenamiento",
    ]


def _fit_all(train: list[dict]) -> dict:
    models = {"detector_2.0.0": {"kind": "detector"}}
    for name in FEATURES:
        models[f"umbral_{name}"] = _fit_threshold(train, name)
    models["regla_bucle_o_quieto"] = _fit_loop_or_quiet(train)
    models["logistica_seis_senales"] = _fit_logistic(train)
    models["mejor_senal_en_entrenamiento"] = _fit_best_feature(train)
    return models


def _apply(model: dict, row: dict) -> bool:
    kind = model["kind"]
    if kind == "detector":
        return _truthy(row.get("alerta_visual_actual"))
    if kind == "none":
        return False
    if kind == "threshold":
        value = _optional_float(row.get(model["feature"]))
        if value is None:
            return False
        if model["direction"] == "ge":
            return value >= model["threshold"]
        return value <= model["threshold"]
    if kind == "or":
        return _apply(model["left"], row) or _apply(model["right"], row)
    if kind == "logistic":
        value = _logistic_probability(model, row)
        if value is None:
            return False
        return value >= model["threshold"]
    raise RuntimeError(f"Modelo desconocido: {kind}")


def _fit_threshold(train: list[dict], feature: str) -> dict:
    usable = [( _optional_float(row.get(feature)), row["etiqueta"]) for row in train]
    usable = [(value, label) for value, label in usable if value is not None]
    if len({label for _value, label in usable}) < 2 or not usable:
        return {"kind": "none", "feature": feature}
    candidates = sorted({value for value, _label in usable})
    best = {"youden": -1.0, "specificity": -1.0, "threshold": None, "direction": "ge"}
    for direction in ("ge", "le"):
        for threshold in candidates:
            pairs = []
            for value, label in usable:
                alert = value >= threshold if direction == "ge" else value <= threshold
                pairs.append((label, alert))
            block = _metric_block(pairs)
            score = _youden(block)
            specificity = block["especificidad_true"] if block["especificidad_true"] is not None else -1
            if (score, specificity, threshold or -1) > (best["youden"], best["specificity"], best["threshold"] or -1):
                best = {"youden": score, "specificity": specificity, "threshold": threshold, "direction": direction}
    if best["youden"] <= 0:
        return {"kind": "none", "feature": feature}
    return {"kind": "threshold", "feature": feature, **best}


def _fit_loop_or_quiet(train: list[dict]) -> dict:
    loop_model = _fit_threshold(train, "bucle")
    quiet_model = _fit_threshold(train, "tramo_quieto_max_s")
    candidates = [loop_model, quiet_model, {"kind": "or", "left": loop_model, "right": quiet_model, "feature": "bucle_o_quieto"}]
    best_model = {"kind": "none", "feature": "bucle_o_quieto"}
    best_score = (-1.0, -1.0)
    for model in candidates:
        pairs = [(row["etiqueta"], _apply(model, row)) for row in train]
        block = _metric_block(pairs)
        score = _rank(block)
        if score > best_score:
            best_score = score
            best_model = model
    return best_model


def _fit_best_feature(train: list[dict]) -> dict:
    best = {"kind": "none", "feature": MISSING}
    best_score = (-1.0, -1.0)
    for feature in FEATURES:
        model = _fit_threshold(train, feature)
        pairs = [(row["etiqueta"], _apply(model, row)) for row in train]
        block = _metric_block(pairs)
        score = _rank(block)
        if score > best_score:
            best_score = score
            best = model
    return best


def _fit_logistic(train: list[dict]) -> dict:
    matrix = []
    labels = []
    for row in train:
        values = [_optional_float(row.get(name)) for name in FEATURES]
        if any(value is None for value in values):
            continue
        matrix.append(values)
        labels.append(1.0 if row["etiqueta"] == POSITIVE else 0.0)
    if len(set(labels)) < 2 or len(matrix) < 4:
        return {"kind": "none", "feature": "logistica"}
    raw = np.asarray(matrix, dtype=float)
    target = np.asarray(labels, dtype=float)
    mean = raw.mean(axis=0)
    std = raw.std(axis=0)
    std[std < 1e-9] = 1.0
    scaled = (raw - mean) / std
    design = np.column_stack([np.ones(len(scaled)), scaled])
    weights = np.zeros(design.shape[1])
    for _step in range(800):
        linear = np.clip(design @ weights, -20, 20)
        probability = 1.0 / (1.0 + np.exp(-linear))
        gradient = design.T @ (probability - target) / len(target)
        gradient[1:] += weights[1:] / len(target)
        weights -= 0.05 * gradient
    train_probability = 1.0 / (1.0 + np.exp(-np.clip(design @ weights, -20, 20)))
    best_threshold = 1.1
    best_score = (-1.0, -1.0)
    for threshold in sorted(set(np.round(train_probability, 4))):
        pairs = [(POSITIVE if label else "TRUE", bool(prob >= threshold)) for label, prob in zip(labels, train_probability)]
        block = _metric_block(pairs)
        score = _rank(block)
        if score > best_score or (score == best_score and threshold > best_threshold):
            best_score = score
            best_threshold = float(threshold)
    if best_score[0] <= 0:
        return {"kind": "none", "feature": "logistica"}
    return {
        "kind": "logistic",
        "feature": "logistica",
        "weights": weights,
        "mean": mean,
        "std": std,
        "threshold": best_threshold,
    }


def _logistic_probability(model: dict, row: dict) -> float | None:
    values = [_optional_float(row.get(name)) for name in FEATURES]
    if any(value is None for value in values):
        return None
    scaled = (np.asarray(values, dtype=float) - model["mean"]) / model["std"]
    design = np.concatenate([[1.0], scaled])
    linear = float(np.clip(design @ model["weights"], -20, 20))
    return float(1.0 / (1.0 + np.exp(-linear)))


def _write_models(path: Path, rows: list[dict], study: dict, external: dict, accepted: dict | None) -> None:
    records = []
    detector_pairs = [(row["etiqueta"], _truthy(row.get("alerta_visual_actual"))) for row in rows]
    records.append(_record("detector_2.0.0", "auditoria_18", detector_pairs, "Recálculo del detector fijo sobre las 18 carpetas. No se reentrenó."))
    for name, pairs in study["predictions"].items():
        records.append(_record(name, "loo_sin_caso_aceptado", [(label, alert) for label, alert, _row, _model in pairs], "Umbral o coeficientes elegidos solo con los otros videos del pliegue."))
    if accepted:
        for name, alert in external.items():
            records.append(
                _record(
                    name,
                    "caso_aceptado_externo",
                    [(accepted["etiqueta"], alert)],
                    "Una sola aplicación del modelo ajustado con los otros 17. Este resultado no volvió al ajuste.",
                )
            )
    columns = list(records[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(records)


def _record(name: str, split: str, pairs: list[tuple[str, bool]], note: str) -> dict:
    block = _metric_block(pairs)
    youden = _youden(block)
    return {
        "modelo": name,
        "conjunto": split,
        "n": block["n"],
        "clase_positiva": "carpeta FALSE",
        "sensibilidad": _cell(block["sensibilidad_false"]),
        "intervalo_sensibilidad_95": _cell(block["intervalo_sensibilidad_95"]),
        "especificidad": _cell(block["especificidad_true"]),
        "intervalo_especificidad_95": _cell(block["intervalo_especificidad_95"]),
        "precision": _cell(block["precision_alertas"]),
        "verdaderos_positivos": block["verdaderos_positivos"],
        "falsos_positivos": block["falsos_positivos"],
        "falsos_negativos": block["falsos_negativos"],
        "verdaderos_negativos": block["verdaderos_negativos"],
        "youden": "" if youden is None else round(youden, 4),
        "nota": note,
    }


def _write_errors(path: Path, rows: list[dict], study: dict, external: dict, accepted: dict | None, audit: dict) -> None:
    records = []
    accepted_id = accepted["ruta_relativa"] if accepted else None
    for row in rows:
        alert = _truthy(row.get("alerta_visual_actual"))
        kind = _error_kind(row["etiqueta"], alert)
        if kind not in {"falso_positivo", "falso_negativo"} and row["ruta_relativa"] != accepted_id:
            continue
        records.append(_error_row(row, "detector_2.0.0", alert, audit, accepted_id))
    for name, pairs in study["predictions"].items():
        if name == "detector_2.0.0":
            continue
        for label, alert, row, model in pairs:
            if _error_kind(label, alert) not in {"falso_positivo", "falso_negativo"}:
                continue
            item = _error_row(row, name, alert, audit, accepted_id)
            item["metrica_observada"] = _model_metric(model, row)
            records.append(item)
    if accepted:
        for name, alert in external.items():
            if name == "detector_2.0.0":
                continue
            item = _error_row(accepted, name, alert, audit, accepted_id)
            item["conjunto"] = "caso_aceptado_externo"
            records.append(item)
    columns = [
        "archivo",
        "etiqueta_carpeta",
        "resultado_tiktok",
        "modelo",
        "conjunto",
        "alerta",
        "tipo_contra_carpeta",
        "metrica_observada",
        "inicio_s",
        "fin_s",
        "que_falta",
        "contradice_hipotesis",
        "nota",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def _error_row(row: dict, model: str, alert: bool, audit: dict, accepted_id: str | None) -> dict:
    detail = audit.get(Path(row["ruta_relativa"]).name, {})
    start, end = _span(detail, row, alert)
    return {
        "archivo": Path(row["ruta_relativa"]).name,
        "etiqueta_carpeta": row["etiqueta"],
        "resultado_tiktok": "aceptado" if row["ruta_relativa"] == accepted_id else "desconocido",
        "modelo": model,
        "conjunto": "detector_sobre_carpetas" if model == "detector_2.0.0" else "loo_sin_caso_aceptado",
        "alerta": "alerta" if alert else "sin alerta",
        "tipo_contra_carpeta": _error_kind(row["etiqueta"], alert),
        "metrica_observada": _detector_metric(row),
        "inicio_s": start,
        "fin_s": end,
        "que_falta": _missing_story(row, detail),
        "contradice_hipotesis": _contradiction(row),
        "nota": _note(row, accepted_id),
    }


def _features_md(rows: list[dict], check: dict, accepted: dict | None) -> str:
    labels = {label: [row for row in rows if row["etiqueta"] == label] for label in ("TRUE", "FALSE")}
    lines = [
        "# Comparación de características",
        "",
        f"Detector de referencia {DETECTOR_VERSION}. Esta comparación no modifica sus umbrales.",
        "",
        "TRUE y FALSE son las carpetas del dataset. No se leen como aprobación ni como sanción.",
        "",
        f"Videos leídos: {len(rows)}. TRUE: {len(labels['TRUE'])}. FALSE: {len(labels['FALSE'])}.",
        "La matriz recalculada desde video_features.csv coincide con confusion_matrix.csv y con validation_results.json.",
        f"Sensibilidad sobre carpeta FALSE: {check['recalculado']['sensibilidad_false']}. "
        f"Especificidad sobre carpeta TRUE: {check['recalculado']['especificidad_true']}. "
        f"Precisión de alertas: {check['recalculado']['precision_alertas']}.",
        "",
        "Con 18 videos las medianas se mueven si entra o sale un solo archivo. Una diferencia de medianas no demuestra una causa.",
        "",
        "## Distribución",
        "",
    ]
    for name in FEATURES:
        true_values = _numbers(labels["TRUE"], name)
        false_values = _numbers(labels["FALSE"], name)
        true_summary = _summary(true_values)
        false_summary = _summary(false_values)
        lines.append(
            f"- {name}: TRUE n={true_summary['n']} mediana {true_summary['mediana']} "
            f"(p25 {true_summary['p25']}, p75 {true_summary['p75']}); "
            f"FALSE n={false_summary['n']} mediana {false_summary['mediana']} "
            f"(p25 {false_summary['p25']}, p75 {false_summary['p75']}). "
            f"Ausentes TRUE {_missing_count(rows, 'TRUE', name)}, FALSE {_missing_count(rows, 'FALSE', name)}."
        )
    lines += ["", "## Conteos descriptivos", "", "Estos cortes solo describen el lote. No se copian a Ajustes.", ""]
    cuts = {
        "tramo quieto ≥ 1,2 s": lambda row: _float(row.get("tramo_quieto_max_s")) >= 1.2,
        "baja variación ≥ 0,12": lambda row: _float(row.get("proporcion_baja_variacion")) >= 0.12,
        "fotogramas repetidos ≥ 0,10": lambda row: _float(row.get("proporcion_fotogramas_repetidos")) >= 0.1,
        "bucle medido": lambda row: _float(row.get("bucle")) >= 1,
        "8 o más cortes": lambda row: _float(row.get("transiciones")) >= 8,
        "cambio de centro": lambda row: _float(row.get("cambios_centro")) >= 1,
    }
    for title, test in cuts.items():
        lines.append(_count_line(rows, title, test))
    lines += [
        "",
        "## Combinaciones",
        "",
        _count_line(rows, "bucle y tramo quieto ≥ 1,2 s", lambda row: _float(row.get("bucle")) >= 1 and _float(row.get("tramo_quieto_max_s")) >= 1.2),
        _count_line(rows, "bucle sin tramo quieto ≥ 1,2 s", lambda row: _float(row.get("bucle")) >= 1 and _float(row.get("tramo_quieto_max_s")) < 1.2),
        _count_line(rows, "tramo quieto ≥ 1,2 s sin bucle", lambda row: _float(row.get("bucle")) < 1 and _float(row.get("tramo_quieto_max_s")) >= 1.2),
        "",
        "El tramo quieto y la baja variación tienen mediana más alta en TRUE. El bucle tiene mediana más alta en FALSE y también aparece en TRUE. El cambio de centro aparece en un solo video.",
        "",
    ]
    if accepted:
        lines += [
            "## Caso con resultado indicado",
            "",
            f"`{Path(accepted['ruta_relativa']).name}` mide un tramo quieto de {accepted['tramo_quieto_max_s']} s y un riesgo global de {accepted['riesgo_global_estimado']}.",
            "La carpeta de ese archivo sigue siendo la etiqueta original. El resultado de TikTok usado aquí es el indicado para esta evaluación, no un campo leído del video.",
            "",
        ]
    return "\n".join(lines)


def _plan_md(rows: list[dict], study: dict, external: dict, accepted: dict | None, check: dict) -> str:
    counts: dict[str, int] = {}
    for choice in study["choices"]:
        counts[choice] = counts.get(choice, 0) + 1
    loo_detector = _metric_block([(label, alert) for label, alert, _row, _model in study["predictions"]["detector_2.0.0"]])
    lines = [
        "# Plan de validación externa",
        "",
        "Este experimento distingue las etiquetas de carpeta. No predice sanciones de TikTok Shop.",
        "",
        f"La auditoría de las 18 filas coincide con los archivos históricos: {check['coincide']}.",
        "Los umbrales de producción no se modificaron. No se entrenó un modelo para sustituir al detector 2.0.0.",
        "",
        "## Caso aceptado, fuera del ajuste",
        "",
    ]
    if accepted:
        quiet = _float(accepted["tramo_quieto_max_s"])
        severity = round(min(100.0, quiet / SAT_HOLD_S * 100.0), 2)
        lines += [
            f"El único video con tramo quieto {ACCEPTED_QUIET_S} s y riesgo global {ACCEPTED_RISK} es `{Path(accepted['ruta_relativa']).name}`.",
            "Quien encargó esta evaluación lo indicó como aceptado por TikTok Shop. La base local de Marco no tiene ese resultado guardado, así que no se presenta como un registro oficial exportado del archivo.",
            "No entró en ningún entrenamiento ni en la elección de umbrales. Cada modelo se ajustó con los otros 17 y se aplicó una sola vez a este video.",
            "",
            "### Por qué el riesgo global queda en 46,95",
            "",
            "La gravedad técnica de un tramo es `min(100, duración / sat_hold_s × 100)` con `sat_hold_s` = 4.",
            f"{quiet} / 4 × 100 = {severity}. Esa cifra es la gravedad del tramo, no una probabilidad de incumplimiento.",
            f"La suma de componentes visuales guardada es {accepted['suma_componentes']}: el tramo aporta como máximo `min({quiet}/4, 1) × 35` y la proporción de baja variación aporta sobre el peso 25.",
            "El riesgo visual mostrado es el máximo entre esa suma y la gravedad técnica. 46,95 es mayor que la suma, así que el riesgo visual queda en 46,95.",
            "El riesgo global no baja de la gravedad visual máxima. Por eso el 46,95 también queda como riesgo global, aunque el promedio de módulos sea menor.",
            "La categoría usa la suma de componentes, no ese máximo. 1,88 s está por debajo de `high_hold_s` = 3, así que el tramo no abre por sí solo la categoría de riesgo alto.",
            "La detección del segmento estático y la cifra de riesgo son dos lecturas distintas. Ninguna de las dos documenta la decisión de TikTok.",
            "",
            "Predicción externa, sin volver a ajustar:",
            "",
        ]
        for name, alert in external.items():
            lines.append(f"- {name}: {'alerta' if alert else 'sin alerta'}.")
    else:
        lines.append("No se encontró un único video con tramo quieto de 1,878 s y riesgo 46,95. El resultado de TikTok queda desconocido y no se apartó ningún archivo.")
    lines += [
        "",
        "## Validación usada para comparar",
        "",
        "Dejando un video fuera en cada iteración, sobre los 17 archivos que no son el caso aceptado. La señal y el umbral de cada pliegue salen solo del entrenamiento de ese pliegue.",
        f"El detector fijo, en esos 17, tiene sensibilidad {loo_detector['sensibilidad_false']}, especificidad {loo_detector['especificidad_true']} y precisión {loo_detector['precision_alertas']}.",
        "Esas tasas son inestables: hay 5 videos en la carpeta FALSE y los intervalos del lote completo ya van, en sensibilidad, de 0,38 a 0,96.",
        "",
        "Veces que cada señal ganó el pliegue de la regla simple: " + ", ".join(f"{name} {count}" for name, count in sorted(counts.items())) + ".",
        "",
        "## Qué merece otra prueba",
        "",
        _recommendation(study),
        "El tramo quieto no pasa a producción: en las carpetas su mediana es más alta en TRUE, y el caso indicado como aceptado llega a riesgo 46,95 por un tramo de 1,88 s.",
        "Ninguna tasa de este archivo sustituye al detector 2.0.0. Hace falta otro lote, con el resultado de TikTok guardado aparte, antes de probar una señal en sombra.",
        "",
    ]
    return "\n".join(lines)


def _recommendation(study: dict) -> str:
    ranked = []
    for name, pairs in study["predictions"].items():
        block = _metric_block([(label, alert) for label, alert, _row, _model in pairs])
        score = _youden(block)
        ranked.append((score if score is not None else -1, name, block))
    ranked.sort(reverse=True)
    best_score, best_name, best_block = ranked[0]
    detector = next(item for item in ranked if item[1] == "detector_2.0.0")
    quiet_rules = ", ".join(sorted({item["quieto"] for item in study.get("rules", [])})) or MISSING
    lead = (
        f"En los 17 videos, `{best_name}` tuvo Youden {round(best_score, 4)} "
        f"y el detector {round(detector[0], 4) if detector[0] is not None else MISSING}. "
        f"Sensibilidad {best_block['sensibilidad_false']}, especificidad {best_block['especificidad_true']}."
    )
    return (
        lead
        + f" La regla de tramo quieto elegida dentro de los pliegues fue: {quiet_rules}. "
        "Esa dirección alerta cuando el tramo es corto, no cuando es largo, así que no respalda usar la quietud como señal de la carpeta FALSE. "
        "La prueba adicional que sí queda abierta es medir la duración del bucle, aparte del indicador sí/no, en videos nuevos y con el resultado de TikTok guardado fuera del MP4. "
        "No se cambia el detector con el Youden de estos 17."
    )


def _rule_label(model: dict) -> str:
    if model.get("kind") != "threshold":
        return "sin alerta"
    relation = "≥" if model.get("direction") == "ge" else "≤"
    return f"{model.get('feature')} {relation} {model.get('threshold')}"


def _count_line(rows: list[dict], title: str, test) -> str:
    parts = []
    for label in ("TRUE", "FALSE"):
        group = [row for row in rows if row["etiqueta"] == label]
        yes = [Path(row["ruta_relativa"]).name for row in group if test(row)]
        parts.append(f"{label} {len(yes)}/{len(group)}")
    false_without = [Path(row["ruta_relativa"]).name[:12] for row in rows if row["etiqueta"] == "FALSE" and not test(row)]
    true_with = [Path(row["ruta_relativa"]).name[:12] for row in rows if row["etiqueta"] == "TRUE" and test(row)]
    return (
        f"- {title}: {parts[0]}, {parts[1]}. "
        f"TRUE con el patrón: {len(true_with)}. FALSE sin el patrón: {len(false_without)}."
    )


def _detector_metric(row: dict) -> str:
    quiet = _float(row.get("tramo_quieto_max_s"))
    severity = round(min(100.0, quiet / SAT_HOLD_S * 100.0), 2) if quiet else 0.0
    return (
        f"tramo_quieto_max_s={row.get('tramo_quieto_max_s')}; "
        f"gravedad_si_el_tramo_fija_el_pico={severity}; "
        f"gravedad_visual={row.get('gravedad_visual')}; "
        f"suma_componentes={row.get('suma_componentes')}; "
        f"bucle={row.get('bucle')}; cortes={row.get('transiciones')}; "
        f"cambio_centro={row.get('cambios_centro')}"
    )


def _model_metric(model: dict, row: dict) -> str:
    feature = model.get("feature") or MISSING
    if feature in {MISSING, "logistica", "bucle_o_quieto"}:
        return feature
    value = row.get(feature)
    return f"{feature}={value if value not in (None, '') else MISSING}"


def _span(detail: dict, row: dict, alert: bool) -> tuple[str, str]:
    if not alert:
        return (MISSING, MISSING)
    spans = []
    loop = detail.get("bucle_intervalo") or ""
    if _float(row.get("bucle")) >= 1 and loop and loop != MISSING:
        spans.extend(_parse_spans(loop))
    static = detail.get("segmentos_estaticos_tiempos") or ""
    if static and static != MISSING:
        spans.extend(_parse_spans(static))
    if not spans:
        return (MISSING, MISSING)
    start, end, _length = max(spans, key=lambda item: item[2])
    return start, end


def _parse_spans(text: str) -> list[tuple[str, str, float]]:
    found = []
    for token in text.replace(";", " ").split():
        if "-" not in token:
            continue
        start, end = token.split("-", 1)
        try:
            length = float(end) - float(start)
        except ValueError:
            continue
        if length > 0:
            found.append((start, end, length))
    return found


def _missing_story(row: dict, detail: dict) -> str:
    gaps = ["transcripción no disponible", "resultado de TikTok no está dentro del MP4"]
    if _float(row.get("bucle")) >= 1 and (detail.get("bucle_intervalo") in {None, "", MISSING}):
        gaps.append("el intervalo del bucle no se guardó")
    if not row.get("texto_ocr"):
        gaps.append("OCR de seis instantes sin texto")
    return "; ".join(gaps)


def _contradiction(row: dict) -> str:
    if row["etiqueta"] == "TRUE" and _float(row.get("tramo_quieto_max_s")) >= 1.2:
        return "Un tramo quieto de al menos 1,2 s también aparece en la carpeta TRUE."
    if row["etiqueta"] == "FALSE" and _float(row.get("bucle")) < 1:
        return "Hay un video de la carpeta FALSE sin bucle medido."
    if row["etiqueta"] == "FALSE" and _float(row.get("tramo_quieto_max_s")) < 1.2:
        return "La carpeta FALSE también contiene videos sin tramo quieto largo."
    if row["etiqueta"] == "TRUE" and _float(row.get("bucle")) >= 1:
        return "El bucle también aparece en la carpeta TRUE."
    return "Sin una excepción adicional en estas cuatro comparaciones."


def _note(row: dict, accepted_id: str | None) -> str:
    if row["ruta_relativa"] == accepted_id:
        return "Resultado indicado como aceptado. La alerta del detector no se usó para cambiar umbrales."
    if _truthy(row.get("alerta_visual_actual")) and _float(row.get("gravedad_visual")) > _float(row.get("suma_componentes")):
        return "La gravedad técnica supera la suma de componentes y fija el riesgo visual mostrado."
    if not _truthy(row.get("alerta_visual_actual")) and _float(row.get("bucle")) >= 1:
        return "Hay un bucle en la métrica, pero la categoría visual no llegó a alerta."
    return "La comparación es contra la carpeta, no contra una decisión de TikTok."


def _error_kind(label: str, alert: bool) -> str:
    if label == POSITIVE and alert:
        return "verdadero_positivo"
    if label == POSITIVE and not alert:
        return "falso_negativo"
    if label != POSITIVE and alert:
        return "falso_positivo"
    return "verdadero_negativo"


def _rank(block: dict) -> tuple[float, float]:
    youden = _youden(block)
    specificity = block["especificidad_true"]
    return (
        youden if youden is not None else -1.0,
        specificity if specificity is not None else -1.0,
    )


def _youden(block: dict) -> float | None:
    if block["sensibilidad_false"] is None or block["especificidad_true"] is None:
        return None
    return block["sensibilidad_false"] + block["especificidad_true"] - 1


def _audit_index(path: Path | None) -> dict:
    if path is None or not path.is_file():
        return {}
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    return {row["archivo"]: row for row in rows}


def _missing_count(rows: list[dict], label: str, key: str) -> int:
    return sum(1 for row in rows if row.get("etiqueta") == label and _optional_float(row.get(key)) is None)


def _cell(value) -> str:
    if value is None or value == "":
        return MISSING
    return str(value)


def _truthy(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "alerta"}


def _float(value) -> float:
    parsed = _optional_float(value)
    return 0.0 if parsed is None else parsed


def _optional_float(value) -> float | None:
    if value is None or str(value).strip() in {"", MISSING}:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
