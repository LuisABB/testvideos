"""Auditoría por video. No cambia etiquetas, videos ni umbrales.

La etiqueta TRUE o FALSE sale del nombre de la carpeta. El contenedor MP4
no trae ese campo. Sí trae un comentario ``vid:`` y ``aigc_label_type``,
igual a 0 en los archivos revisados. Eso no define qué significa la carpeta.
"""

from __future__ import annotations

import csv
import json
import subprocess
from collections import Counter
from pathlib import Path

from app.config import PROJECT_ROOT
from app.dataset_eval import EVAL_DIR
from app.motion import analyze_video
from app.version import DETECTOR_VERSION

MISSING = "No disponible"
POSITIVE_CLASS_NOTE = (
    "En las tasas ya calculadas, la clase positiva es la etiqueta de carpeta FALSE "
    "y la alerta de Marco es la predicción. Es una convención para comparar columnas. "
    "El archivo no dice que FALSE sea un rechazo ni que TRUE sea una aprobación."
)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def container_tags(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return {"vid_contenedor": MISSING, "aigc_info": MISSING, "error_contenedor": result.stderr.strip() or "ffprobe no leyó las etiquetas"}
    tags = json.loads(result.stdout).get("format", {}).get("tags", {})
    return {
        "vid_contenedor": tags.get("comment") or MISSING,
        "aigc_info": tags.get("aigc_info") or MISSING,
        "error_contenedor": "",
    }


def segment_fields(motion: dict | None) -> dict:
    if motion is None:
        return {
            "segmentos_estaticos_n": MISSING,
            "segmentos_estaticos_tiempos": MISSING,
            "cortes_tiempos": MISSING,
            "bucle_intervalo": MISSING,
            "negro_tiempos": MISSING,
            "cambios_centro_tiempos": MISSING,
        }
    static = []
    cuts = []
    blacks = []
    for segment in motion["segments"]:
        span = f"{segment['start_s']:.2f}-{segment['end_s']:.2f}"
        if segment["label"] in {"frozen", "static"}:
            static.append(f"{segment['label']} {span}")
        elif segment["label"] == "cut":
            cuts.append(span)
        elif segment["label"] == "black":
            blacks.append(span)
    loops = [
        f"{item['start_s']:.2f}-{item['end_s']:.2f}"
        for item in motion["findings"]
        if item["type"] == "loop"
    ]
    changes = [
        f"{item['start_s']:.2f}-{item['end_s']:.2f}"
        for item in motion["findings"]
        if item["type"] == "aspect_change"
    ]
    loop_text = "; ".join(loops) if loops else MISSING
    return {
        "segmentos_estaticos_n": len(static),
        "segmentos_estaticos_tiempos": "; ".join(static) if static else "",
        "cortes_tiempos": "; ".join(cuts) if cuts else "",
        "bucle_intervalo": loop_text,
        "negro_tiempos": "; ".join(blacks) if blacks else "",
        "cambios_centro_tiempos": "; ".join(changes) if changes else "",
    }


def audit_rows(features: list[dict], inventory: list[dict], details: dict[str, dict] | None = None) -> list[dict]:
    by_path = {row.get("ruta_relativa"): row for row in inventory}
    rows = []
    for feature in features:
        if feature.get("error_extraccion"):
            continue
        path = feature.get("ruta_relativa") or ""
        meta = by_path.get(path, {})
        extra = (details or {}).get(path, {})
        label = feature.get("etiqueta") or meta.get("etiqueta") or MISSING
        resolution = _resolution(meta)
        ocr = feature.get("texto_ocr") or ""
        rows.append(
            {
                "archivo": Path(path).name or MISSING,
                "ruta_relativa": path,
                "etiqueta_carpeta": label,
                "duracion_s": _or_missing(meta.get("duracion_s") or feature.get("duracion_s")),
                "resolucion": resolution,
                "relacion_aspecto": meta.get("relacion_aspecto") or MISSING,
                "fps": _or_missing(meta.get("fps")),
                "tramo_quieto_max_s": _or_missing(feature.get("tramo_quieto_max_s")),
                "proporcion_baja_variacion": _or_missing(feature.get("proporcion_baja_variacion")),
                "segmentos_congelados": _or_missing(feature.get("segmentos_congelados")),
                "segmentos_casi_estaticos": _or_missing(feature.get("segmentos_casi_estaticos")),
                "segmentos_estaticos_n": extra.get("segmentos_estaticos_n", MISSING),
                "segmentos_estaticos_tiempos": extra.get("segmentos_estaticos_tiempos", MISSING),
                "cortes_n": _or_missing(feature.get("transiciones")),
                "cortes_s": _or_missing(feature.get("cortes_s")),
                "cortes_tiempos": extra.get("cortes_tiempos", MISSING),
                "fotogramas_repetidos": _or_missing(feature.get("proporcion_fotogramas_repetidos")),
                "bucle": _or_missing(feature.get("bucle")),
                "bucle_intervalo": extra.get("bucle_intervalo", MISSING),
                "negro_s": _or_missing(feature.get("negro_s")),
                "negro_tiempos": extra.get("negro_tiempos", MISSING),
                "zoom_s": _or_missing(feature.get("zoom_s")),
                "cambios_centro": _or_missing(feature.get("cambios_centro")),
                "cambios_centro_tiempos": extra.get("cambios_centro_tiempos", MISSING),
                "ocr": ocr if ocr else MISSING,
                "errores_texto": _or_missing(feature.get("errores_texto")),
                "afirmaciones": _or_missing(feature.get("afirmaciones")),
                "audio": _audio(feature),
                "transcripcion": MISSING,
                "silencio_s": _or_missing(feature.get("silencio_s")),
                "riesgo_global": _or_missing(feature.get("riesgo_global_estimado")),
                "riesgo_visual": _or_missing(feature.get("riesgo_visual")),
                "gravedad_visual": _or_missing(feature.get("gravedad_visual")),
                "confianza_detector": _or_missing(feature.get("confianza_detector")),
                "categoria_visual": feature.get("categoria_visual") or MISSING,
                "alerta_marco": _alert_text(feature.get("alerta_visual_actual")),
                "alerta_sombra": _alert_text(feature.get("alerta_sombra_oof")),
                "vid_contenedor": extra.get("vid_contenedor", MISSING),
                "aigc_info": extra.get("aigc_info", MISSING),
                "resultado_moderacion_registrado": extra.get("resultado_moderacion_registrado", MISSING),
                "hallazgos_medidos": _signals(feature, extra),
                "limitaciones": extra.get("limitaciones") or (
                    "La etiqueta es el nombre de la carpeta. No está dentro del MP4. "
                    "La transcripción no se ejecutó. El OCR de este lote usa seis instantes."
                ),
            }
        )
    return rows


def comparison_rows(features: list[dict]) -> list[dict]:
    usable = [row for row in features if not row.get("error_extraccion") and row.get("etiqueta") in {"TRUE", "FALSE"}]
    patterns = [
        ("tramo_quieto_al_menos_1_2s", lambda row: _float(row.get("tramo_quieto_max_s")) >= 1.2),
        ("bucle_medido", lambda row: _float(row.get("bucle")) >= 1),
        ("cambio_de_centro", lambda row: _float(row.get("cambios_centro")) >= 1),
        ("error_de_texto", lambda row: _float(row.get("errores_texto")) >= 1),
        ("pantalla_negra", lambda row: _float(row.get("negro_s")) > 0),
        ("zoom", lambda row: _float(row.get("zoom_s")) > 0),
        ("presentacion", lambda row: _float(row.get("presentacion")) >= 1),
        ("fotogramas_repetidos_al_menos_0_1", lambda row: _float(row.get("proporcion_fotogramas_repetidos")) >= 0.1),
        ("ocho_o_mas_cortes", lambda row: _float(row.get("transiciones")) >= 8),
    ]
    rows = []
    true_rows = [row for row in usable if row["etiqueta"] == "TRUE"]
    false_rows = [row for row in usable if row["etiqueta"] == "FALSE"]
    for name, test in patterns:
        true_yes = [row["ruta_relativa"] for row in true_rows if test(row)]
        false_yes = [row["ruta_relativa"] for row in false_rows if test(row)]
        rows.append(
            {
                "patron": name,
                "true_con_patron": len(true_yes),
                "true_sin_patron": len(true_rows) - len(true_yes),
                "false_con_patron": len(false_yes),
                "false_sin_patron": len(false_rows) - len(false_yes),
                "excepciones": _exceptions(true_rows, false_rows, true_yes, false_yes),
                "solidez": "baja: 18 videos y una sola fuente de carpetas",
                "prueba_adicional": "sí, con más videos y el campo de TikTok que originó la carpeta",
            }
        )
    return rows


def write_audit(directory: Path, rows: list[dict], comparison: list[dict], features: list[dict]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    columns = list(rows[0].keys()) if rows else ["archivo", "etiqueta_carpeta"]
    _write(directory / "auditoria_individual.csv", rows, columns)
    _write(directory / "comparacion_true_false.csv", comparison, list(comparison[0].keys()) if comparison else ["patron"])
    (directory / "auditoria_dataset.md").write_text(_dataset_md(rows, comparison, features, directory), encoding="utf-8")
    (directory / "recomendaciones_detector.md").write_text(_recommendations(comparison), encoding="utf-8")
    (directory / "auditoria_resumen.json").write_text(
        json.dumps({"detector_version": DETECTOR_VERSION, "videos": rows, "patrones": comparison, "nota_clase_positiva": POSITIVE_CLASS_NOTE}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def collect_details(features: list[dict], moderation: dict[str, str] | None = None) -> dict[str, dict]:
    details = {}
    moderation = moderation or {}
    for feature in features:
        relative = feature.get("ruta_relativa") or ""
        path = PROJECT_ROOT / relative
        detail = segment_fields(None)
        if path.is_file() and not feature.get("error_extraccion"):
            tags = container_tags(path)
            motion, _samples = analyze_video(str(path))
            detail = segment_fields(motion)
            detail.update(tags)
        else:
            detail.update({"vid_contenedor": MISSING, "aigc_info": MISSING})
        detail["resultado_moderacion_registrado"] = moderation.get(Path(relative).name, MISSING)
        if detail["bucle_intervalo"] == MISSING and _float(feature.get("bucle")) >= 1:
            detail["limitaciones"] = (
                "Hay un bucle en la métrica, pero su intervalo no se guardó porque no superó la duración mínima de un hallazgo. "
                "La transcripción no se ejecutó. La etiqueta de carpeta no está en el MP4."
            )
        details[relative] = detail
    return details


def _dataset_md(rows: list[dict], comparison: list[dict], features: list[dict], directory: Path | None = None) -> str:
    labels = Counter(row["etiqueta_carpeta"] for row in rows)
    aigc = Counter(row["aigc_info"] for row in rows)
    alerts = Counter((row["etiqueta_carpeta"], row["alerta_marco"]) for row in rows)
    lines = [
        "# Auditoría del dataset TRUE / FALSE",
        "",
        f"Detector {DETECTOR_VERSION}. Los videos originales no se modifican y los umbrales de Ajustes no se cambian.",
        "",
        "## De dónde sale la etiqueta",
        "",
        "Marco asigna TRUE o FALSE según la carpeta del archivo (`dataset_eval.discover`). "
        "No hay una llamada a un sistema de TikTok en ese código.",
        "",
        "Cada MP4 revisado trae `comment=vid:…` y `aigc_info`. "
        f"Valores de aigc_info en este lote: {dict(aigc)}. "
        "Ese campo es el mismo en ambas carpetas, así que no es la etiqueta TRUE/FALSE.",
        "",
        "El contenedor no documenta si la carpeta significa aprobación, rechazo, sanción u otra clasificación. "
        "La etiqueta se conserva tal como está en el directorio. "
        "En la base local, el resultado de moderación anotado a mano sigue en pendiente o no existe para la mayoría de estos archivos.",
        "",
        "## Tamaño",
        "",
        f"Filas de auditoría: {len(rows)}. TRUE: {labels.get('TRUE', 0)}. FALSE: {labels.get('FALSE', 0)}.",
        "Dieciocho videos de unos 15 segundos no bastan para estimar decisiones futuras de moderación.",
        "",
        "## Clase positiva de las tasas ya publicadas",
        "",
        POSITIVE_CLASS_NOTE,
        "",
        f"Carpeta FALSE con alerta visual de Marco: {alerts.get(('FALSE', 'alerta'), 0)}.",
        f"Carpeta FALSE sin esa alerta: {alerts.get(('FALSE', 'sin alerta'), 0)}.",
        f"Carpeta TRUE con alerta visual de Marco: {alerts.get(('TRUE', 'alerta'), 0)}.",
        f"Carpeta TRUE sin esa alerta: {alerts.get(('TRUE', 'sin alerta'), 0)}.",
        "",
        "Esas cuatro cifras son la matriz. No dicen que la alerta haya causado la carpeta ni al revés.",
        "",
        *_rate_lines(directory),
        "## Patrones",
        "",
    ]
    for pattern in comparison:
        lines.append(
            f"- {pattern['patron']}: TRUE {pattern['true_con_patron']}/{pattern['true_con_patron'] + pattern['true_sin_patron']}, "
            f"FALSE {pattern['false_con_patron']}/{pattern['false_con_patron'] + pattern['false_sin_patron']}. "
            f"Excepciones: {pattern['excepciones']}. Solidez {pattern['solidez']}."
        )
    lines += [
        "",
        "El tramo quieto mediano es más alto en TRUE. El bucle es más frecuente en FALSE y también aparece en TRUE. "
        "Ninguna de las dos cosas queda demostrada como causa de una decisión de TikTok.",
        "",
        f"Videos con métricas de origen: {len(features)}.",
        "",
    ]
    return "\n".join(lines)


def _recommendations(comparison: list[dict]) -> str:
    return "\n".join(
        [
            "# Recomendaciones para el detector",
            "",
            "No se cambia la configuración de producción. La regla sombra anterior no superó al detector 2.0.0 al dejar cada video fuera.",
            "",
            "## Prioridad 1. Guardar el campo que originó la carpeta",
            "",
            "Evidencia: la etiqueta actual es el directorio. El MP4 solo muestra `vid:` y `aigc_label_type` igual en los 18 archivos.",
            "Prueba: volver a exportar un lote con el nombre del estado de TikTok en un sidecar que no altere el video, y comprobar que la carpeta coincide con ese campo.",
            "",
            "## Prioridad 2. Separar bucle y tramo quieto en la comparación",
            "",
            "Evidencia: en este lote el bucle aparece en 4 de 5 carpetas FALSE y también en parte de TRUE. El tramo quieto largo es más propio de TRUE.",
            "Prueba: en sombra, contar las dos alertas por separado sobre un lote nuevo. No ajustar el umbral con estos 18 videos.",
            "",
            "## Prioridad 3. Intervalo del bucle cuando no llega a hallazgo",
            "",
            "Evidencia: algunos archivos tienen bucle en la métrica y el intervalo queda sin guardar si no supera la duración mínima.",
            "Prueba: añadir el periodo al informe sin cambiar la categoría. Comparar con la versión 2.0.0.",
            "",
            "Hasta que esa comparación exista, no se afirma que el detector haya mejorado.",
            "",
            "Patrones revisados: " + ", ".join(item["patron"] for item in comparison) + ".",
            "",
        ]
    )


def _rate_lines(directory: Path | None) -> list[str]:
    path = (directory or EVAL_DIR) / "validation_results.json"
    if not path.is_file():
        return ["## Tasas", "", "Tasas de la validación anterior: No disponible.", ""]
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = ["## Tasas ya calculadas, sin cambiar umbrales", ""]
    for key, title in (
        ("actual", "Detector 2.0.0"),
        ("sombra_oof", "Regla sombra, cada video fuera de su pliegue"),
        ("propuesta_sobre_todo_el_conjunto", "Propuesta vista sobre el lote completo, no independiente"),
    ):
        block = data.get(key) or data.get("metricas", {}).get(key)
        if not isinstance(block, dict) or "sensibilidad_false" not in block:
            lines.append(f"{title}: No disponible.")
            continue
        sens = block.get("intervalo_sensibilidad_95")
        spec = block.get("intervalo_especificidad_95")
        lines.append(
            f"{title}: sensibilidad {block['sensibilidad_false']} "
            f"(intervalo 95 % {sens}), especificidad {block['especificidad_true']} "
            f"(intervalo 95 % {spec}), precisión de alertas {block['precision_alertas']}, "
            f"falsos positivos {block['falsos_positivos']}, falsos negativos {block['falsos_negativos']}."
        )
    lines.append("")
    lines.append(
        "Sensibilidad = aciertos sobre la carpeta FALSE. Especificidad = no alertas sobre la carpeta TRUE. "
        "Precisión = alertas que caen en FALSE, divididas por todas las alertas. "
        "Si una carpeta tiene cero videos, la tasa correspondiente queda sin calcular."
    )
    lines.append("")
    return lines


def _signals(feature: dict, extra: dict) -> str:
    parts = []
    if _float(feature.get("bucle")) >= 1:
        parts.append("bucle medido")
    longest = _float(feature.get("tramo_quieto_max_s"))
    if longest >= 1.2:
        parts.append(f"tramo quieto de {longest:.2f} s")
    elif feature.get("tramo_quieto_max_s") not in (None, ""):
        parts.append(f"tramo quieto máximo {longest:.2f} s")
    if _float(feature.get("cambios_centro")) >= 1:
        parts.append("cambio en el centro")
    if _float(feature.get("errores_texto")) >= 1:
        parts.append("posible error de texto")
    if not parts:
        parts.append("sin esas cuatro señales")
    times = extra.get("segmentos_estaticos_tiempos")
    if times and times != MISSING:
        parts.append(f"tiempos estáticos: {times}")
    return ". ".join(parts)


def _exceptions(true_rows, false_rows, true_yes, false_yes) -> str:
    true_no = [Path(row["ruta_relativa"]).name for row in true_rows if row["ruta_relativa"] not in true_yes]
    false_no = [Path(row["ruta_relativa"]).name for row in false_rows if row["ruta_relativa"] not in false_yes]
    return f"TRUE sin el patrón: {len(true_no)}. FALSE sin el patrón: {len(false_no)}"


def _resolution(meta: dict) -> str:
    width = meta.get("ancho")
    height = meta.get("alto")
    if width in (None, "") or height in (None, ""):
        return MISSING
    return f"{width}x{height}"


def _audio(feature: dict) -> str:
    value = feature.get("tiene_audio")
    if value in (None, ""):
        return MISSING
    return "sí" if str(value) in {"1", "True", "true"} else "no"


def _alert_text(value) -> str:
    if value in (None, ""):
        return MISSING
    if str(value).strip().lower() in {"1", "true", "alerta"}:
        return "alerta"
    return "sin alerta"


def _or_missing(value) -> str:
    if value is None or value == "":
        return MISSING
    return value


def _float(value) -> float:
    if value in (None, "", MISSING):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _write(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
