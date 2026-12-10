"""Medición experimental de bucles. No cambia el riesgo ni los umbrales.

La señal sombra es el bucle medido, con su intervalo, aunque no entre en el
hallazgo de producción. No se elige un umbral con estos videos.
"""

from __future__ import annotations

import csv
from pathlib import Path

from app.config import PROJECT_ROOT, default_thresholds
from app.moderation_record import ACCEPTED_FILENAME, documented_acceptance
from app.motion import analyze_video
from app.version import DETECTOR_VERSION

MISSING = "No disponible"


def measure_file(path: Path) -> dict:
    before = default_thresholds()
    motion, _samples = analyze_video(str(path))
    if default_thresholds() != before:
        raise RuntimeError("Medir el bucle cambió los umbrales.")
    observation = motion.get("loop_observation")
    return {
        "motion": motion,
        "observacion": observation,
        "riesgo_visual": motion["risk_score"],
        "gravedad_tecnica": motion["technical_severity_peak"],
        "confianza": motion["confidence"],
    }


def shadow_rows(features: list[dict]) -> list[dict]:
    acceptance = documented_acceptance()
    rows = []
    for feature in features:
        if feature.get("error_extraccion"):
            continue
        relative = feature["ruta_relativa"]
        path = PROJECT_ROOT / relative
        measured = measure_file(path) if path.is_file() else None
        observation = measured["observacion"] if measured else None
        filename = Path(relative).name
        rows.append(
            {
                "archivo": filename,
                "etiqueta_carpeta": feature.get("etiqueta") or MISSING,
                "resultado_moderacion": acceptance["resultado_moderacion"] if filename == ACCEPTED_FILENAME else "desconocido",
                "procedencia_moderacion": acceptance["procedencia"] if filename == ACCEPTED_FILENAME else MISSING,
                "fecha_resultado": "desconocida" if filename == ACCEPTED_FILENAME else MISSING,
                "riesgo_visual": measured["riesgo_visual"] if measured else feature.get("riesgo_visual") or MISSING,
                "gravedad_tecnica": measured["gravedad_tecnica"] if measured else feature.get("gravedad_visual") or MISSING,
                "riesgo_global_estimado": feature.get("riesgo_global_estimado") or MISSING,
                "confianza": measured["confianza"] if measured else feature.get("confianza_detector") or MISSING,
                "bucle_detectado": "sí" if observation else "no",
                "bucle_inicio_s": observation["start_s"] if observation else MISSING,
                "bucle_fin_s": observation["end_s"] if observation else MISSING,
                "bucle_duracion_s": observation["duration_s"] if observation else MISSING,
                "bucle_periodo_s": observation["period_s"] if observation else MISSING,
                "entra_en_hallazgo": observation["entra_en_hallazgo"] if observation else MISSING,
                "motivo_si_no_entra": observation["motivo_si_no_entra"] if observation else "",
                "alerta_produccion": "alerta" if str(feature.get("alerta_visual_actual")).lower() == "true" else "sin alerta",
                "senal_sombra": "bucle medido" if observation else "sin bucle medido",
            }
        )
    return rows


def write_shadow(directory: Path, rows: list[dict]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    columns = list(rows[0].keys()) if rows else ["archivo"]
    with (directory / "bucles_experimentales.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    (directory / "sombra_bucles.md").write_text(_markdown(rows), encoding="utf-8")


def _markdown(rows: list[dict]) -> str:
    short = [row for row in rows if row["bucle_detectado"] == "sí" and row["entra_en_hallazgo"] is False]
    lines = [
        "# Señales de bucle en sombra",
        "",
        f"Detector {DETECTOR_VERSION}. Esta medición no cambia el riesgo de producción ni los umbrales.",
        "No se ajustó ningún umbral con estos videos. La señal sombra es haber medido un bucle, con inicio, fin, duración y periodo.",
        "No predice sanciones de TikTok Shop.",
        "",
        "El resultado de moderación solo aparece cuando fue indicado. En el resto queda desconocido.",
        "El riesgo visual, la gravedad técnica, el riesgo global estimado y la confianza siguen en columnas distintas.",
        "",
        f"Videos medidos: {len(rows)}. Bucles que no entran en el hallazgo porque duran menos de min_finding_s: {len(short)}.",
        "",
    ]
    for row in short:
        lines.append(
            f"- `{row['archivo']}`: bucle de {row['bucle_inicio_s']} s a {row['bucle_fin_s']} s "
            f"({row['bucle_duracion_s']} s, periodo {row['bucle_periodo_s']} s). {row['motivo_si_no_entra']}"
        )
    lines += [
        "",
        "El informe de producción solo copia el intervalo cuando el bucle entra en un hallazgo. "
        "Por eso un bucle más corto quedaba como señal sí/no sin inicio ni fin.",
        "",
    ]
    return "\n".join(lines)
