"""Registro de resultados reales de moderación, separado de las señales y del riesgo.

TRUE y FALSE son carpetas. No se copian al resultado de TikTok.
El riesgo heurístico no se convierte en probabilidad. No se entrena un modelo.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
from pathlib import Path

from app.version import DETECTOR_VERSION

TIKTOK_RESULTS = {"aceptado", "rechazado", "sancionado", "pendiente", "desconocido"}
REAL_RESULTS = {"aceptado", "rechazado", "sancionado"}
MISSING = "No disponible"
MIN_REAL_OUTCOMES = 30
MIN_CLASSES = 2


def read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def tiktok_from_evidence(filename: str, evidence: list[dict]) -> dict:
    matches = [item for item in evidence if item.get("archivo") == filename and item.get("resultado_moderacion") in TIKTOK_RESULTS]
    empty = {
        "resultado_tiktok": "desconocido",
        "motivo_tiktok": None,
        "fecha_resultado": None,
        "procedencia": None,
        "evidencia_duplicada": False,
    }
    if len(matches) != 1:
        empty["evidencia_duplicada"] = len(matches) > 1
        return empty
    item = matches[0]
    if item["resultado_moderacion"] != "desconocido" and not item.get("procedencia"):
        empty["evidencia_duplicada"] = False
        return empty
    return {
        "resultado_tiktok": item["resultado_moderacion"],
        "motivo_tiktok": item.get("motivo_tiktok") or None,
        "fecha_resultado": item.get("fecha_resultado") or None,
        "procedencia": item.get("procedencia") or None,
        "evidencia_duplicada": False,
    }


def build_registry(
    inventory: list[dict],
    features: list[dict],
    audit: list[dict],
    loops: list[dict],
    evidence: list[dict],
    analysis_dates: dict[str, str] | None = None,
    finished_analyses: list[dict] | None = None,
    current_hashes: dict[str, str] | None = None,
) -> list[dict]:
    dates = analysis_dates or {}
    analyses = finished_analyses or []
    hashes = current_hashes or {}
    by_route = {row.get("ruta_relativa"): row for row in features}
    audit_by_name = {row.get("archivo"): row for row in audit}
    loop_by_name = {row.get("archivo"): row for row in loops}
    records = []
    for item in inventory:
        if item.get("error_lectura") or str(item.get("compatible")).lower() not in {"true", "1"}:
            continue
        route = item.get("ruta_relativa") or ""
        filename = Path(route).name
        feature = by_route.get(route, {})
        detail = audit_by_name.get(filename, {})
        loop = loop_by_name.get(filename, {})
        outcome = tiktok_from_evidence(filename, evidence)
        if outcome["resultado_tiktok"] == item.get("etiqueta"):
            raise RuntimeError("La etiqueta de carpeta no puede ser el resultado de TikTok.")
        stored_hash = item.get("sha256") or MISSING
        current_hash = hashes.get(filename)
        linked = [row for row in analyses if row.get("archivo") == filename]
        records.append(
            {
                "id_video": Path(filename).stem or MISSING,
                "archivo": filename,
                "hash_archivo": stored_hash,
                "hash_actual": current_hash,
                "archivo_modificado": None if current_hash is None else current_hash != stored_hash,
                "etiqueta_carpeta": item.get("etiqueta") or MISSING,
                "fecha_analisis": dates.get(filename),
                "version_medicion": DETECTOR_VERSION,
                "analisis": linked,
                "senales": _signals(feature, detail, loop),
                "riesgo_heuristico": _heuristic(feature),
                **outcome,
            }
        )
    return records


def audit_records(records: list[dict]) -> list[str]:
    issues = []
    identifiers = [row.get("id_video") for row in records]
    hashes = [row.get("hash_archivo") for row in records]
    names = [row.get("archivo") for row in records]
    if any(not value or value == MISSING for value in identifiers):
        issues.append("hay un video sin identificador estable")
    if len(identifiers) != len(set(identifiers)):
        issues.append("hay identificadores duplicados")
    if any(not value or value == MISSING for value in hashes):
        issues.append("hay un video sin hash")
    if len(hashes) != len(set(hashes)):
        issues.append("hay hashes duplicados")
    if len(names) != len(set(names)):
        issues.append("hay nombres de archivo duplicados")
    if any(row.get("id_video") == row.get("hash_archivo") for row in records):
        issues.append("el identificador es el hash y cambiaría si el archivo cambia")
    for row in records:
        if row.get("archivo_modificado") is True:
            issues.append(f"el archivo {row.get('archivo')} no coincide con el hash guardado")
        if row.get("evidencia_duplicada"):
            issues.append(f"hay evidencias duplicadas para {row.get('archivo')}")
        for analysis in row.get("analisis") or []:
            if not analysis.get("id_analisis"):
                issues.append(f"un análisis de {row.get('archivo')} no tiene identificador")
    return issues


def apply_tiktok_result(record: dict, update: dict) -> dict:
    forbidden = {"etiqueta_carpeta", "senales", "riesgo_heuristico", "hash_archivo", "id_video", "analisis"}
    if forbidden.intersection(update):
        raise ValueError("La actualización no puede cambiar la carpeta, las métricas ni el informe.")
    outcome = update.get("resultado_tiktok")
    if outcome not in TIKTOK_RESULTS:
        raise ValueError("El resultado tiene que ser aceptado, rechazado, sancionado, pendiente o desconocido.")
    if outcome == record.get("etiqueta_carpeta"):
        raise ValueError("La carpeta no es un resultado de TikTok.")
    provenance = _blank_to_none(update.get("procedencia"))
    if outcome != "desconocido" and not provenance:
        raise ValueError("Falta la procedencia del resultado.")
    updated = copy.deepcopy(record)
    updated["resultado_tiktok"] = outcome
    updated["procedencia"] = provenance
    updated["fecha_resultado"] = _blank_to_none(update.get("fecha_resultado"))
    updated["motivo_tiktok"] = _blank_to_none(update.get("motivo_tiktok"))
    updated["evidencia_duplicada"] = False
    if updated["senales"] != record["senales"] or updated["riesgo_heuristico"] != record["riesgo_heuristico"]:
        raise RuntimeError("Las métricas cambiaron al anotar el resultado.")
    return updated


def file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def predictor_status(records: list[dict], independent_validation: bool = False) -> dict:
    real = [row for row in records if row.get("resultado_tiktok") in REAL_RESULTS]
    classes = sorted({row["resultado_tiktok"] for row in real})
    enough = len(real) >= MIN_REAL_OUTCOMES and len(classes) >= MIN_CLASSES and independent_validation
    if enough:
        state = "validado"
    elif real:
        state = "insuficientes_datos"
    else:
        state = "no_calibrado"
    return {
        "estado": state,
        "modelo_entrenado": False,
        "muestra_probabilidades": False,
        "resultados_reales": len(real),
        "clases_reales": classes,
        "desconocidos": sum(row.get("resultado_tiktok") == "desconocido" for row in records),
        "validacion_independiente": independent_validation,
        "motivo": _status_reason(state, len(real), classes),
    }


def write_registry(directory: Path, records: list[dict], status: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    payload = {
        "version_detector": DETECTOR_VERSION,
        "nota": (
            "El resultado de TikTok solo entra si hay una evidencia explícita. "
            "La carpeta TRUE/FALSE y el riesgo heurístico no lo determinan. "
            "No hay un predictor de aceptación entrenado ni una probabilidad."
        ),
        "estado_predictor": status,
        "auditoria": audit_records(records),
        "registros": records,
    }
    (directory / "registro_moderacion.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (directory / "estado_predictor.json").write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_signals(directory / "indice_senales_visuales.csv", records)


def _signals(feature: dict, detail: dict, loop: dict) -> dict:
    return {
        "tramo_quieto_max_s": _value(detail.get("tramo_quieto_max_s"), feature.get("tramo_quieto_max_s")),
        "segmentos_estaticos": _value(detail.get("segmentos_estaticos_tiempos"), ""),
        "cortes_n": _value(detail.get("cortes_n"), feature.get("transiciones")),
        "cortes_s": _value(detail.get("cortes_s"), feature.get("cortes_s")),
        "cortes_tiempos": _value(detail.get("cortes_tiempos"), ""),
        "fotogramas_repetidos": _value(detail.get("fotogramas_repetidos"), feature.get("proporcion_fotogramas_repetidos")),
        "bucle_detectado": loop.get("bucle_detectado") or ("sí" if str(feature.get("bucle")) in {"1", "1.0"} else "no"),
        "bucle_inicio_s": loop.get("bucle_inicio_s") or MISSING,
        "bucle_fin_s": loop.get("bucle_fin_s") or MISSING,
        "bucle_duracion_s": loop.get("bucle_duracion_s") or MISSING,
        "bucle_periodo_s": loop.get("bucle_periodo_s") or MISSING,
        "cambios_centro": _value(detail.get("cambios_centro"), feature.get("cambios_centro")),
        "cambios_centro_tiempos": _value(detail.get("cambios_centro_tiempos"), ""),
        "negro_s": _value(detail.get("negro_s"), feature.get("negro_s")),
        "ocr": _value(detail.get("ocr"), feature.get("texto_ocr")),
    }


def _heuristic(feature: dict) -> dict:
    return {
        "riesgo_visual": feature.get("riesgo_visual") or MISSING,
        "gravedad_tecnica": feature.get("gravedad_visual") or MISSING,
        "riesgo_global_estimado": feature.get("riesgo_global_estimado") or MISSING,
        "confianza": feature.get("confianza_detector") or MISSING,
        "alerta_heuristica": "alerta" if str(feature.get("alerta_visual_actual")).lower() == "true" else "sin alerta",
        "es_probabilidad": False,
    }


def _write_signals(path: Path, records: list[dict]) -> None:
    columns = [
        "archivo",
        "id_video",
        "hash_archivo",
        "etiqueta_carpeta",
        "tramo_quieto_max_s",
        "segmentos_estaticos",
        "cortes_n",
        "cortes_s",
        "cortes_tiempos",
        "fotogramas_repetidos",
        "bucle_detectado",
        "bucle_inicio_s",
        "bucle_fin_s",
        "bucle_duracion_s",
        "bucle_periodo_s",
        "cambios_centro",
        "cambios_centro_tiempos",
        "negro_s",
        "ocr",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for record in records:
            row = {"archivo": record["archivo"], "id_video": record["id_video"], "hash_archivo": record["hash_archivo"], "etiqueta_carpeta": record["etiqueta_carpeta"]}
            row.update(record["senales"])
            writer.writerow(row)


def _blank_to_none(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _value(primary, fallback):
    if primary not in (None, ""):
        return primary
    if fallback not in (None, ""):
        return fallback
    return MISSING


def _status_reason(state: str, count: int, classes: list[str]) -> str:
    if state == "no_calibrado":
        return "No hay resultados reales de TikTok registrados. El predictor no está calibrado y no muestra probabilidades."
    if state == "insuficientes_datos":
        return (
            f"Hay {count} resultado(s) real(es) de TikTok, clases {classes or ['ninguna']}. "
            "No alcanzan para una evaluación fiable ni hay una validación con videos independientes. No se muestra una probabilidad."
        )
    return "Hay una validación independiente documentada. Aun así, este módulo no convierte el riesgo heurístico en probabilidad."
