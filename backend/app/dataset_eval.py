"""Inventario y evaluación local de carpetas etiquetadas TRUE y FALSE.

Las etiquetas las asignó quien usa Marco. No son un dictamen de TikTok.
El resultado no cambia los umbrales de producción.
"""

from __future__ import annotations

import csv
import hashlib
import math
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

from app.audio import analyze_audio
from app.claims import find_claims
from app.config import PROJECT_ROOT, default_thresholds
from app.db import get_thresholds
from app.media import grab_frames, probe
from app.motion import VideoError, _ahash, analyze_video
from app.ocr import read_frames
from app.report import global_category, global_score
from app.version import DETECTOR_VERSION
from app.vision import indicator_score

SEED = 20261022
EVAL_DIR = PROJECT_ROOT / "evaluacion"
COMPATIBLE_EXTENSIONS = {".mp4", ".mov", ".webm"}
KNOWN_EXTENSIONS = COMPATIBLE_EXTENSIONS | {".m4v", ".mkv"}
LONGEST_GRID = (0.8, 1.2, 1.6, 2.0, 2.5, 3.0)
RATIO_GRID = (0.04, 0.08, 0.12, 0.20, 0.35)
NEAR_HAMMING = 6.0
LABEL_NOTE = (
    "TRUE y FALSE son etiquetas asignadas en estas carpetas. "
    "No se han verificado como aprobación o rechazo oficiales de TikTok."
)


def discover(true_dir: Path, false_dir: Path) -> list[dict]:
    """Recorre las dos carpetas. Cada archivo queda en el inventario."""
    rows = []
    for label, root in (("TRUE", true_dir), ("FALSE", false_dir)):
        if not root.exists():
            rows.append(
                {
                    "ruta_relativa": str(root),
                    "etiqueta": label,
                    "formato": "",
                    "compatible": False,
                    "error_lectura": "La carpeta no existe.",
                    "path": None,
                }
            )
            continue
        files = [item for item in root.rglob("*") if item.is_file()]
        if not files:
            rows.append(
                {
                    "ruta_relativa": _relative(root),
                    "etiqueta": label,
                    "formato": "",
                    "compatible": False,
                    "error_lectura": "La carpeta no contiene archivos.",
                    "path": None,
                }
            )
            continue
        for path in sorted(files):
            suffix = path.suffix.lower()
            rows.append(
                {
                    "ruta_relativa": _relative(path),
                    "etiqueta": label,
                    "formato": suffix.lstrip("."),
                    "compatible": suffix in COMPATIBLE_EXTENSIONS,
                    "error_lectura": "" if suffix in KNOWN_EXTENSIONS else "Extensión no reconocida como video.",
                    "path": path,
                }
            )
    return rows


def inventory_files(rows: list[dict]) -> list[dict]:
    inventoried = []
    for row in rows:
        item = dict(row)
        path = item.get("path")
        item["duracion_s"] = ""
        item["ancho"] = ""
        item["alto"] = ""
        item["relacion_aspecto"] = ""
        item["fps"] = ""
        item["tiene_audio"] = ""
        item["tamano_bytes"] = ""
        item["sha256"] = ""
        item["firma_visual"] = ""
        if path is None:
            inventoried.append(item)
            continue
        item["tamano_bytes"] = path.stat().st_size
        item["sha256"] = _sha256(path)
        if item["error_lectura"]:
            inventoried.append(item)
            continue
        try:
            meta = probe(path)
        except VideoError as exc:
            item["error_lectura"] = str(exc)
            inventoried.append(item)
            continue
        item.update(
            {
                "duracion_s": meta["duration_s"],
                "ancho": meta["width"],
                "alto": meta["height"],
                "relacion_aspecto": meta["aspect"],
                "fps": meta["fps"] if meta["fps"] is not None else "",
                "tiene_audio": int(bool(meta["has_audio"])),
                "meta": meta,
            }
        )
        item["firma_visual"] = _visual_signature(path, float(meta["duration_s"]))
        inventoried.append(item)
    return _assign_groups(inventoried)


def extract_features(rows: list[dict], settings: dict | None = None) -> list[dict]:
    settings = {**default_thresholds(), **(settings or get_thresholds())}
    features = []
    for row in rows:
        base = _blank_feature(row)
        path = row.get("path")
        if path is None or row.get("error_lectura") or not row.get("compatible"):
            if not base["error_extraccion"]:
                base["error_extraccion"] = row.get("error_lectura") or "No se analiza: formato no compatible."
            features.append(base)
            continue
        try:
            motion, _samples = analyze_video(str(path), settings)
            base.update(_motion_fields(motion))
            ocr_fragments, ocr_status = _ocr(path, float(motion["duration_s"]))
            claims = find_claims(ocr_fragments)
            audio = analyze_audio(path, row.get("meta") or {"has_audio": row.get("tiene_audio"), "duration_s": row.get("duracion_s")}, False)
            base.update(_text_audio_fields(ocr_fragments, ocr_status, claims, audio, motion))
            decision = _production_decision(motion, claims, audio, settings)
            base.update(decision)
        except Exception as exc:  # noqa: BLE001 — un archivo no debe tumbar el lote
            base["error_extraccion"] = str(exc)
        features.append(base)
    return features


def compare_groups(features: list[dict]) -> dict:
    usable = [row for row in features if not row.get("error_extraccion")]
    true_rows = [row for row in usable if row["etiqueta"] == "TRUE"]
    false_rows = [row for row in usable if row["etiqueta"] == "FALSE"]
    keys = [
        "duracion_s",
        "movimiento_s",
        "proporcion_movimiento",
        "baja_variacion_s",
        "proporcion_baja_variacion",
        "tramo_quieto_max_s",
        "transiciones",
        "cortes_s",
        "segmentos_congelados",
        "segmentos_casi_estaticos",
        "negro_s",
        "zoom_s",
        "bucle",
        "presentacion",
        "cambios_centro",
        "gravedad_visual",
        "riesgo_visual",
        "confianza_detector",
        "proporcion_fotogramas_repetidos",
        "errores_texto",
        "afirmaciones",
        "silencio_s",
        "proporcion_silencio",
    ]
    distributions = {}
    for key in keys:
        left = _numbers(true_rows, key)
        right = _numbers(false_rows, key)
        distributions[key] = {
            "TRUE": _summary(left),
            "FALSE": _summary(right),
            "diferencia_medianas_false_menos_true": _subtract(_median(right), _median(left)),
            "separacion": _separation(left, right),
        }
    ranked = sorted(distributions.items(), key=lambda item: item[1]["separacion"], reverse=True)
    return {
        "n_true": len(true_rows),
        "n_false": len(false_rows),
        "n_con_error": sum(1 for row in features if row.get("error_extraccion")),
        "resoluciones": Counter(f"{row.get('ancho')}x{row.get('alto')}" for row in usable),
        "duracion": {
            "TRUE": _summary(_numbers(true_rows, "duracion_s")),
            "FALSE": _summary(_numbers(false_rows, "duracion_s")),
        },
        "distribuciones": distributions,
        "variables_que_separan": [key for key, payload in ranked if payload["separacion"] >= 0.35],
        "homogeneo_en_formato": len({(row.get("ancho"), row.get("alto")) for row in usable}) <= 2,
    }


def validate(features: list[dict]) -> dict:
    usable = [row for row in features if not row.get("error_extraccion") and row.get("etiqueta") in {"TRUE", "FALSE"}]
    groups: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(usable):
        groups[str(row.get("grupo") or row["ruta_relativa"])].append(index)
    oof_alert: list[bool | None] = [None] * len(usable)
    chosen: list[tuple[float, float]] = []
    for indexes in groups.values():
        held = set(indexes)
        train = [index for index in range(len(usable)) if index not in held]
        labels = {usable[index]["etiqueta"] for index in train}
        if labels != {"TRUE", "FALSE"}:
            continue
        rule = choose_threshold(usable, train)
        chosen.append(rule)
        for index in indexes:
            oof_alert[index] = shadow_alert(usable[index], rule[0], rule[1])
            _assert_no_leak(index, train)
    proposal = _modal_rule(chosen)
    for index, row in enumerate(usable):
        row["alerta_actual"] = bool(row.get("alerta_visual_actual"))
        row["alerta_sombra_oof"] = oof_alert[index]
        row["alerta_sombra_propuesta"] = shadow_alert(row, proposal[0], proposal[1]) if proposal else None
    current_pairs = [(row["etiqueta"], bool(row["alerta_actual"])) for row in usable]
    oof_pairs = [(usable[index]["etiqueta"], bool(oof_alert[index])) for index in range(len(usable)) if oof_alert[index] is not None]
    proposal_pairs = [(row["etiqueta"], bool(row["alerta_sombra_propuesta"])) for row in usable] if proposal else []
    small = len(usable) < 30 or sum(row["etiqueta"] == "FALSE" for row in usable) < 15
    return {
        "detector_version": DETECTOR_VERSION,
        "semilla": SEED,
        "nota_etiquetas": LABEL_NOTE,
        "procedimiento": (
            "Validación cruzada dejando fuera un grupo cada vez. "
            "Un grupo reúne duplicados exactos y parecidos visuales para que una versión no caiga en el entrenamiento y en la prueba. "
            "En cada pliegue se elige el par (tramo quieto máximo, proporción de baja variación) con mejor índice de Youden "
            "dentro de una rejilla fija. El desempate prefiere más especificidad y, después, umbrales más altos. "
            "La presentación de fotos dispara la alerta sombra sin entrar en la rejilla. "
            "No hay un tercer conjunto de prueba: el tamaño no da para partir en entrenamiento, validación y prueba independientes."
        ),
        "caracteristicas": [
            "tramo_quieto_max_s",
            "proporcion_baja_variacion",
            "presentacion",
        ],
        "rejilla_tramo_s": list(LONGEST_GRID),
        "rejilla_proporcion": list(RATIO_GRID),
        "grupos": len(groups),
        "muestra_pequena": small,
        "fiable_para_predecir_sanciones": False,
        "aplicado_a_produccion": False,
        "limitacion": (
            "Con este tamaño, y con dos videos que ya se habían inspeccionado al revisar la fórmula, "
            "las tasas no estiman el comportamiento ante videos nuevos ni ante una sanción futura de TikTok. "
            "Sirven para ver cómo se separan estas carpetas."
            if small
            else "La separación entre grupos se hizo por duplicados y versiones. Aun así, la etiqueta no es una probabilidad de sanción."
        ),
        "propuesta": {
            "tramo_quieto_max_s": proposal[0] if proposal else None,
            "proporcion_baja_variacion": proposal[1] if proposal else None,
            "origen": "Moda de las reglas elegidas en los pliegues de entrenamiento. No sustituye los umbrales guardados en Ajustes.",
        },
        "reglas_por_pliegue": [{"tramo_quieto_max_s": item[0], "proporcion_baja_variacion": item[1]} for item in chosen],
        "actual": _metric_block(current_pairs),
        "sombra_oof": _metric_block(oof_pairs),
        "propuesta_sobre_todo_el_conjunto": {
            **_metric_block(proposal_pairs),
            "advertencia": "Esta cifra mira los mismos videos que inspiraron la moda de la regla. No es una prueba independiente.",
        },
        "videos": [
            {
                "ruta_relativa": row["ruta_relativa"],
                "etiqueta": row["etiqueta"],
                "grupo": row.get("grupo"),
                "duracion_s": row.get("duracion_s"),
                "ancho": row.get("ancho"),
                "alto": row.get("alto"),
                "tramo_quieto_max_s": row.get("tramo_quieto_max_s"),
                "proporcion_baja_variacion": row.get("proporcion_baja_variacion"),
                "proporcion_movimiento": row.get("proporcion_movimiento"),
                "categoria_visual": row.get("categoria_visual"),
                "riesgo_visual": row.get("riesgo_visual"),
                "gravedad_visual": row.get("gravedad_visual"),
                "confianza_detector": row.get("confianza_detector"),
                "riesgo_global_estimado": row.get("riesgo_global_estimado"),
                "bucle": row.get("bucle"),
                "cambios_centro": row.get("cambios_centro"),
                "alerta_actual": row.get("alerta_actual"),
                "alerta_sombra_oof": row.get("alerta_sombra_oof"),
                "alerta_sombra_propuesta": row.get("alerta_sombra_propuesta"),
            }
            for row in usable
        ],
    }


def shadow_alert(row: dict, longest_s: float, ratio: float) -> bool:
    if row.get("presentacion"):
        return True
    longest = row.get("tramo_quieto_max_s")
    static_ratio = row.get("proporcion_baja_variacion")
    if longest is None or static_ratio is None:
        return False
    return float(longest) >= longest_s or float(static_ratio) >= ratio


def choose_threshold(rows: list[dict], train_indexes: list[int]) -> tuple[float, float]:
    best_key = None
    best_rule = (LONGEST_GRID[-1], RATIO_GRID[-1])
    for longest_s in LONGEST_GRID:
        for ratio in RATIO_GRID:
            pairs = [(rows[index]["etiqueta"], shadow_alert(rows[index], longest_s, ratio)) for index in train_indexes]
            true_positive, false_positive, false_negative, true_negative = _counts(pairs)
            sensitivity = _rate(true_positive, true_positive + false_negative)
            specificity = _rate(true_negative, true_negative + false_positive)
            youden = sensitivity + specificity - 1
            key = (youden, specificity, sensitivity, longest_s, ratio)
            if best_key is None or key > best_key:
                best_key = key
                best_rule = (longest_s, ratio)
    return best_rule


def write_outputs(inventory: list[dict], features: list[dict], comparison: dict, validation: dict, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    _write_csv(
        directory / "dataset_inventory.csv",
        inventory,
        [
            "ruta_relativa",
            "etiqueta",
            "formato",
            "compatible",
            "duracion_s",
            "ancho",
            "alto",
            "relacion_aspecto",
            "fps",
            "tiene_audio",
            "tamano_bytes",
            "sha256",
            "grupo",
            "tipo_duplicado",
            "error_lectura",
        ],
    )
    _write_csv(
        directory / "video_features.csv",
        features,
        [
            "ruta_relativa",
            "etiqueta",
            "grupo",
            "duracion_s",
            "movimiento_s",
            "proporcion_movimiento",
            "baja_variacion_s",
            "proporcion_baja_variacion",
            "tramo_quieto_max_s",
            "planos",
            "transiciones",
            "cortes_s",
            "segmentos_congelados",
            "segmentos_casi_estaticos",
            "negro_s",
            "zoom_s",
            "bucle",
            "presentacion",
            "cambios_centro",
            "gravedad_visual",
            "suma_componentes",
            "riesgo_visual",
            "categoria_visual",
            "confianza_detector",
            "proporcion_fotogramas_repetidos",
            "fragmentos_ocr",
            "errores_texto",
            "afirmaciones",
            "texto_ocr",
            "tiene_audio",
            "silencio_s",
            "proporcion_silencio",
            "riesgo_global_estimado",
            "categoria_global",
            "alerta_visual_actual",
            "alerta_global_actual",
            "alerta_sombra_oof",
            "alerta_sombra_propuesta",
            "error_extraccion",
        ],
    )
    _write_confusion(directory / "confusion_matrix.csv", validation)
    (directory / "validation_results.json").write_text(
        _json(validation | {"comparacion": _public_comparison(comparison)}),
        encoding="utf-8",
    )
    (directory / "propuesta_umbrales.json").write_text(
        _json(
            {
                "detector_version": DETECTOR_VERSION,
                "semilla": SEED,
                "aplicado_a_produccion": False,
                "nota": validation["propuesta"]["origen"],
                "alerta_sombra_si": (
                    "presentacion, o tramo_quieto_max_s >= umbral, o proporcion_baja_variacion >= umbral. "
                    "No es una probabilidad de sanción."
                ),
                **validation["propuesta"],
            }
        ),
        encoding="utf-8",
    )
    (directory / "dataset_analysis.md").write_text(_markdown(inventory, comparison, validation), encoding="utf-8")


def _production_decision(motion: dict, claims: dict, audio: dict, settings: dict) -> dict:
    aspect = [item for item in motion["findings"] if item["type"] == "aspect_change"]
    product_score = 40.0 if aspect else None
    product_status = "ok" if aspect else "skipped"
    ai_score, ai_category, _indicators = indicator_score(motion, len(aspect))
    modules = {
        "visual": {
            "risk_score": motion["risk_score"],
            "status": "ok",
            "category": motion["category"],
            "technical_severity_peak": motion.get("technical_severity_peak") or 0,
        },
        "commercial": {
            "risk_score": claims["risk_score"],
            "status": "ok",
            "category": claims["category"],
        },
        "product": {
            "risk_score": product_score,
            "status": product_status,
            "category": "revisar" if aspect else None,
        },
        "ai": {"risk_score": ai_score, "status": "ok", "category": ai_category},
        "audio": {"risk_score": 0.0, "status": "ok", "category": "sin_alertas_importantes"},
    }
    score, _formula, _components, _average, _peak = global_score(modules, settings)
    category = global_category(modules, score)
    return {
        "riesgo_global_estimado": score,
        "categoria_global": category,
        "alerta_visual_actual": motion["category"] in {"revisar", "riesgo_alto"},
        "alerta_global_actual": category in {"revisar", "riesgo_alto"},
    }


def _motion_fields(motion: dict) -> dict:
    segments = motion["segments"]
    duration = float(motion["duration_s"] or 0)
    frozen = [segment for segment in segments if segment["label"] == "frozen"]
    static = [segment for segment in segments if segment["label"] == "static"]
    black_s = sum(_duration(segment) for segment in segments if segment["label"] == "black")
    zoom_s = sum(_duration(segment) for segment in segments if segment["label"] == "zoom")
    motion_s = float(motion["real_motion_s"])
    return {
        "duracion_s": duration,
        "movimiento_s": motion_s,
        "proporcion_movimiento": round(motion_s / duration, 4) if duration else 0,
        "baja_variacion_s": motion["low_variation_s"],
        "proporcion_baja_variacion": motion.get("static_ratio", 0),
        "tramo_quieto_max_s": motion["longest_low_variation_s"],
        "planos": motion.get("shot_count", 0),
        "transiciones": motion.get("transition_count", motion["cut_count"]),
        "cortes_s": motion["cut_s"],
        "segmentos_congelados": len(frozen),
        "segmentos_casi_estaticos": len(static),
        "negro_s": round(black_s, 3),
        "zoom_s": round(zoom_s, 3),
        "bucle": int(bool(motion["loop"])),
        "presentacion": int(bool(motion["slideshow"])),
        "cambios_centro": sum(1 for item in motion["findings"] if item["type"] == "aspect_change"),
        "gravedad_visual": motion.get("technical_severity_peak", 0),
        "suma_componentes": motion.get("component_sum", motion["risk_score"]),
        "riesgo_visual": motion["risk_score"],
        "categoria_visual": motion["category"],
        "confianza_detector": motion["confidence"],
        "proporcion_fotogramas_repetidos": motion.get("repeated_frame_ratio", 0),
    }


def _text_audio_fields(fragments: list[dict], ocr_status: str, claims: dict, audio: dict, motion: dict) -> dict:
    silence = audio.get("silence") or {}
    silent_s = float(silence.get("silent_s") or 0)
    duration = float(motion["duration_s"] or 0) or 1
    texts = [fragment.get("text") or "" for fragment in fragments]
    return {
        "fragmentos_ocr": len(fragments),
        "errores_texto": len(claims.get("typos") or []),
        "afirmaciones": len(claims.get("claims") or []),
        "texto_ocr": " | ".join(texts)[:500],
        "ocr_estado": ocr_status,
        "tiene_audio": int(bool(audio.get("has_audio"))),
        "silencio_s": round(silent_s, 3) if silence else "",
        "proporcion_silencio": round(silent_s / duration, 4) if silence else "",
    }


def _ocr(path: Path, duration: float) -> tuple[list[dict], str]:
    if duration <= 0:
        return [], "sin_duracion"
    stamps = [round(duration * fraction, 3) for fraction in (0.1, 0.25, 0.4, 0.55, 0.7, 0.85)]
    frames = grab_frames(path, stamps)
    result = read_frames(frames)
    return list(result.get("fragments") or []), result.get("status") or "desconocido"


def _blank_feature(row: dict) -> dict:
    return {
        "ruta_relativa": row.get("ruta_relativa"),
        "etiqueta": row.get("etiqueta"),
        "grupo": row.get("grupo"),
        "ancho": row.get("ancho"),
        "alto": row.get("alto"),
        "duracion_s": row.get("duracion_s"),
        "tiene_audio": row.get("tiene_audio"),
        "error_extraccion": row.get("error_lectura") or "",
        "alerta_sombra_oof": "",
        "alerta_sombra_propuesta": "",
    }


def _assign_groups(rows: list[dict]) -> list[dict]:
    indexes = [index for index, row in enumerate(rows) if row.get("sha256")]
    parent = {index: index for index in indexes}

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        parent[find(left)] = find(right)

    by_hash: dict[str, list[int]] = defaultdict(list)
    for index in indexes:
        by_hash[rows[index]["sha256"]].append(index)
    for members in by_hash.values():
        for index in members[1:]:
            union(members[0], index)
    for left_pos, left in enumerate(indexes):
        for right in indexes[left_pos + 1:]:
            if rows[left]["sha256"] == rows[right]["sha256"]:
                continue
            distance = _signature_distance(rows[left].get("firma_visual") or "", rows[right].get("firma_visual") or "")
            duration_gap = _duration_gap(rows[left].get("duracion_s"), rows[right].get("duracion_s"))
            if distance is not None and distance <= NEAR_HAMMING and duration_gap <= 1.0:
                union(left, right)
    groups: dict[int, list[int]] = defaultdict(list)
    for index in indexes:
        groups[find(index)].append(index)
    for members in groups.values():
        hashes = {rows[index]["sha256"] for index in members}
        kind = "unico" if len(members) == 1 else "exacto" if len(hashes) == 1 else "parecido"
        name = min(rows[index]["ruta_relativa"] for index in members)
        for index in members:
            rows[index]["grupo"] = name
            rows[index]["tipo_duplicado"] = kind
    for row in rows:
        row.setdefault("grupo", row.get("ruta_relativa") or "")
        row.setdefault("tipo_duplicado", "no_calculado" if row.get("error_lectura") else "unico")
    return rows


def _visual_signature(path: Path, duration: float) -> str:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        return ""
    pieces = []
    try:
        for fraction in (0.2, 0.4, 0.6, 0.8):
            capture.set(cv2.CAP_PROP_POS_MSEC, duration * fraction * 1000)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            bits = _ahash(gray)
            pieces.append("".join(str(int(bit)) for bit in bits))
    finally:
        capture.release()
    return "|".join(pieces)


def _signature_distance(left: str, right: str) -> float | None:
    left_parts = [part for part in left.split("|") if part]
    right_parts = [part for part in right.split("|") if part]
    if len(left_parts) < 3 or len(right_parts) < 3:
        return None
    count = min(len(left_parts), len(right_parts))
    distances = []
    for index in range(count):
        distances.append(sum(bit_a != bit_b for bit_a, bit_b in zip(left_parts[index], right_parts[index])))
    return float(np.mean(distances))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _duration(segment: dict) -> float:
    return max(0.0, float(segment["end_s"]) - float(segment["start_s"]))


def _duration_gap(left, right) -> float:
    if left == "" or right == "" or left is None or right is None:
        return 999.0
    return abs(float(left) - float(right))


def _numbers(rows: list[dict], key: str) -> list[float]:
    values = []
    for row in rows:
        value = row.get(key)
        if value == "" or value is None:
            continue
        values.append(float(value))
    return values


def _median(values: list[float]) -> float | None:
    return _percentile(values, 0.5)


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * fraction
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def _summary(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mediana": None, "p25": None, "p75": None, "min": None, "max": None}
    return {
        "n": len(values),
        "mediana": round(_median(values), 4),
        "p25": round(_percentile(values, 0.25), 4),
        "p75": round(_percentile(values, 0.75), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


def _subtract(left: float | None, right: float | None) -> float | None:
    if left is None or right is None:
        return None
    return round(left - right, 4)


def _separation(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    left_summary = _summary(left)
    right_summary = _summary(right)
    gap = abs((right_summary["mediana"] or 0) - (left_summary["mediana"] or 0))
    spread = abs((left_summary["p75"] or 0) - (left_summary["p25"] or 0)) + abs((right_summary["p75"] or 0) - (right_summary["p25"] or 0))
    return round(gap / (spread + 1e-6), 4)


def _counts(pairs: list[tuple[str, bool]]) -> tuple[int, int, int, int]:
    true_positive = sum(label == "FALSE" and alert for label, alert in pairs)
    false_negative = sum(label == "FALSE" and not alert for label, alert in pairs)
    false_positive = sum(label == "TRUE" and alert for label, alert in pairs)
    true_negative = sum(label == "TRUE" and not alert for label, alert in pairs)
    return true_positive, false_positive, false_negative, true_negative


def _rate(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator


def _wilson(successes: int, total: int) -> list[float] | None:
    if total <= 0:
        return None
    z = 1.96
    proportion = successes / total
    denominator = 1 + z ** 2 / total
    center = (proportion + z ** 2 / (2 * total)) / denominator
    margin = z * math.sqrt(proportion * (1 - proportion) / total + z ** 2 / (4 * total ** 2)) / denominator
    return [round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4)]


def _metric_block(pairs: list[tuple[str, bool]]) -> dict:
    true_positive, false_positive, false_negative, true_negative = _counts(pairs)
    sensitivity_n = true_positive + false_negative
    specificity_n = true_negative + false_positive
    precision_n = true_positive + false_positive
    return {
        "n": len(pairs),
        "sensibilidad_false": round(_rate(true_positive, sensitivity_n), 4) if sensitivity_n else None,
        "especificidad_true": round(_rate(true_negative, specificity_n), 4) if specificity_n else None,
        "precision_alertas": round(_rate(true_positive, precision_n), 4) if precision_n else None,
        "falsos_positivos": false_positive,
        "falsos_negativos": false_negative,
        "verdaderos_positivos": true_positive,
        "verdaderos_negativos": true_negative,
        "intervalo_sensibilidad_95": _wilson(true_positive, sensitivity_n),
        "intervalo_especificidad_95": _wilson(true_negative, specificity_n),
        "matriz": {
            "FALSE_alerta": true_positive,
            "FALSE_sin_alerta": false_negative,
            "TRUE_alerta": false_positive,
            "TRUE_sin_alerta": true_negative,
        },
    }


def _modal_rule(chosen: list[tuple[float, float]]) -> tuple[float, float] | None:
    if not chosen:
        return None
    ranking = Counter(chosen).most_common()
    top_count = ranking[0][1]
    tied = [rule for rule, count in ranking if count == top_count]
    return max(tied)


def _assert_no_leak(test_index: int, train_indexes: list[int]) -> None:
    if test_index in train_indexes:
        raise RuntimeError("Un video quedó a la vez en entrenamiento y en prueba.")


def _public_comparison(comparison: dict) -> dict:
    payload = dict(comparison)
    payload["resoluciones"] = dict(payload["resoluciones"])
    return payload


def _write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def _write_confusion(path: Path, validation: dict) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["detector", "etiqueta_observada", "prediccion", "casos"])
        for name, block in (("actual", validation["actual"]), ("sombra_oof", validation["sombra_oof"])):
            matrix = block["matriz"]
            writer.writerow([name, "FALSE", "alerta", matrix["FALSE_alerta"]])
            writer.writerow([name, "FALSE", "sin_alerta", matrix["FALSE_sin_alerta"]])
            writer.writerow([name, "TRUE", "alerta", matrix["TRUE_alerta"]])
            writer.writerow([name, "TRUE", "sin_alerta", matrix["TRUE_sin_alerta"]])


def _direction_lines(comparison: dict) -> str:
    lines = ["Dirección de la diferencia (mediana FALSE menos mediana TRUE):", ""]
    for key in comparison["variables_que_separan"]:
        diff = comparison["distribuciones"][key]["diferencia_medianas_false_menos_true"]
        if diff is None:
            continue
        side = "FALSE queda por encima" if diff > 0 else "TRUE queda por encima" if diff < 0 else "las medianas coinciden"
        lines.append(f"- {key}: {diff}. {side}.")
    return "\n".join(lines)


def _case_reading(validation: dict) -> str:
    videos = validation.get("videos") or []
    missed = [item["ruta_relativa"] for item in videos if item["etiqueta"] == "FALSE" and not item.get("alerta_actual")]
    alarmed = [item["ruta_relativa"] for item in videos if item["etiqueta"] == "TRUE" and item.get("alerta_actual")]
    false_with_loop = [item for item in videos if item["etiqueta"] == "FALSE" and item.get("bucle")]
    false_static = [
        item["ruta_relativa"]
        for item in videos
        if item["etiqueta"] == "FALSE" and float(item.get("tramo_quieto_max_s") or 0) >= 1.2
    ]
    return "\n".join(
        [
            "## Lectura de este lote",
            "",
            "En estas carpetas la mediana del tramo quieto es más alta en TRUE que en FALSE. "
            "Una regla que solo mire segundos estáticos tiende a marcar videos de TRUE y a dejar fuera varios de FALSE.",
            "",
            f"FALSE con un bucle medido: {len(false_with_loop)}. "
            f"FALSE con un tramo quieto de al menos 1,2 s: {len(false_static)}.",
            f"El detector actual no alerta en {len(missed)} video de FALSE y sí alerta en {len(alarmed)} videos de TRUE.",
            "La regla sombra, ajustada solo con tramo quieto y proporción de baja variación, no mejora esa detección al dejar cada video fuera de su propio ajuste. "
            "Por eso no se copia a Ajustes.",
            "",
            "El OCR de este lote lee seis instantes de cada video. Un texto breve puede no aparecer en la muestra.",
        ]
    )


def _markdown(inventory: list[dict], comparison: dict, validation: dict) -> str:
    files = [row for row in inventory if row.get("path") or row.get("tamano_bytes") != ""]
    readable = [row for row in inventory if not row.get("error_lectura") and row.get("compatible")]
    errors = [row for row in inventory if row.get("error_lectura")]
    sizes = [int(row["tamano_bytes"]) for row in inventory if str(row.get("tamano_bytes")).isdigit()]
    true_n = sum(1 for row in inventory if row.get("etiqueta") == "TRUE" and (row.get("path") or row.get("tamano_bytes") != ""))
    false_n = sum(1 for row in inventory if row.get("etiqueta") == "FALSE" and (row.get("path") or row.get("tamano_bytes") != ""))
    exact = sum(row.get("tipo_duplicado") == "exacto" for row in inventory)
    similar = sum(row.get("tipo_duplicado") == "parecido" for row in inventory)
    lines = [
        "# Evaluación del dataset TRUE / FALSE",
        "",
        LABEL_NOTE,
        "",
        f"Versión del detector: {DETECTOR_VERSION}. Semilla: {SEED}.",
        "",
        "## Inventario",
        "",
        f"- Archivos registrados: {len(files)}. TRUE: {true_n}. FALSE: {false_n}.",
        f"- Legibles y compatibles con Marco (MP4, MOV, WebM): {len(readable)}.",
        f"- Con error o formato no reconocido: {len(errors)}.",
        f"- Tamaño total: {sum(sizes)} bytes.",
        f"- Duplicados exactos: {exact} archivos dentro de grupos. Parecidos visuales: {similar} archivos.",
        "",
        "Ningún archivo se omitió del CSV. Un corte de escena no se cuenta como movimiento del producto. "
        "Una métrica visual no demuestra por sí sola una infracción.",
        "",
        "## Comparación",
        "",
        f"Videos con métricas: TRUE {comparison['n_true']}, FALSE {comparison['n_false']}.",
        f"Variables con mayor separación de medianas respecto a su dispersión: {', '.join(comparison['variables_que_separan']) or 'ninguna con separación clara'}.",
        "",
        "La separación es `|mediana FALSE − mediana TRUE| / (rango intercuartílico de ambos + un épsilon)`. "
        "El signo importa: un valor negativo quiere decir que la mediana de FALSE es más baja que la de TRUE. "
        "No es una prueba de que la variable cause una sanción.",
        "",
        _direction_lines(comparison),
        "",
        _case_reading(validation),
        "",
        "## Validación",
        "",
        validation["procedimiento"],
        "",
        validation["limitacion"],
        "",
        f"Alerta visual actual: sensibilidad FALSE {validation['actual']['sensibilidad_false']}, "
        f"especificidad TRUE {validation['actual']['especificidad_true']}, "
        f"precisión {validation['actual']['precision_alertas']}. "
        f"Intervalo de sensibilidad al 95 %: {validation['actual']['intervalo_sensibilidad_95']}.",
        "",
        f"Alerta sombra, fuera de cada grupo: sensibilidad {validation['sombra_oof']['sensibilidad_false']}, "
        f"especificidad {validation['sombra_oof']['especificidad_true']}, "
        f"precisión {validation['sombra_oof']['precision_alertas']}.",
        "",
        f"Propuesta no aplicada: tramo quieto >= {validation['propuesta']['tramo_quieto_max_s']} s "
        f"o proporción de baja variación >= {validation['propuesta']['proporcion_baja_variacion']}, "
        "o patrón de presentación. Los umbrales de Ajustes no se modificaron.",
        "",
        "Estas tasas no predicen sanciones futuras.",
        "",
    ]
    if errors:
        lines.append("## Archivos con incidencia")
        lines.append("")
        for row in errors:
            lines.append(f"- {row.get('ruta_relativa')}: {row.get('error_lectura')}")
        lines.append("")
    return "\n".join(lines)


def _json(payload: dict) -> str:
    import json

    return json.dumps(payload, ensure_ascii=False, indent=2)
