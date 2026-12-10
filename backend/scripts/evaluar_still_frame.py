"""Arma el experimento de Still Frame Content sin reescribir mediciones viejas."""

import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.acceptance_registry import file_sha256, read_csv
from app.config import PROJECT_ROOT, default_thresholds
from app.dataset_eval import EVAL_DIR
from app.still_frame_experiment import (
    OUTPUT_NAMES,
    PROTECTED_NAMES,
    assert_production_unchanged,
    documented_outcome,
    leave_one_video_out,
    write_outputs,
)


def _report(database: Path, analysis_id: str) -> dict | None:
    if not database.is_file():
        return None
    connection = sqlite3.connect(database)
    row = connection.execute("SELECT report_json FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
    connection.close()
    if not row or not row[0]:
        return None
    return json.loads(row[0])


def _temporal(audit: dict) -> dict:
    return {
        "tramo_quieto_max_s": audit.get("tramo_quieto_max_s") or "",
        "segmentos_estaticos": audit.get("segmentos_estaticos_tiempos") or "",
        "bucle_intervalo": audit.get("bucle_intervalo") or "",
        "cortes_tiempos": audit.get("cortes_tiempos") or "",
        "proporcion_fotogramas_repetidos": audit.get("fotogramas_repetidos") or "",
    }


def build_labels(inventory: list[dict], features: list[dict], audit: list[dict], report: dict | None) -> dict:
    by_route = {row.get("ruta_relativa"): row for row in features}
    by_name = {row.get("archivo"): row for row in audit}
    records = []
    for item in inventory:
        if item.get("error_lectura") or str(item.get("compatible")).lower() not in {"true", "1"}:
            continue
        route = item.get("ruta_relativa") or ""
        filename = Path(route).name
        feature = by_route.get(route, {})
        detail = by_name.get(filename, {})
        outcome = documented_outcome(filename, report if filename.endswith("3c1930145fea878691cfb314e0231450.mp4") else None)
        stored_hash = item.get("sha256") or ""
        current = file_sha256(PROJECT_ROOT / route)
        record = {
            "id_video": Path(filename).stem,
            "archivo": filename,
            "hash_archivo": stored_hash,
            "hash_actual": current,
            "archivo_modificado": None if current is None else current != stored_hash,
            "etiqueta_carpeta": item.get("etiqueta"),
            "tramo_quieto_max_s": feature.get("tramo_quieto_max_s"),
            "proporcion_baja_variacion": feature.get("proporcion_baja_variacion"),
            "proporcion_fotogramas_repetidos": feature.get("proporcion_fotogramas_repetidos"),
            "bucle": feature.get("bucle"),
            "transiciones": feature.get("transiciones"),
            "cortes_s": feature.get("cortes_s"),
            "segmentos_congelados": feature.get("segmentos_congelados"),
            "segmentos_casi_estaticos": feature.get("segmentos_casi_estaticos"),
            "negro_s": feature.get("negro_s"),
            "zoom_s": feature.get("zoom_s"),
            "cambios_centro": feature.get("cambios_centro"),
            "alerta_visual_actual": str(feature.get("alerta_visual_actual")).lower() == "true",
            "evidencia_temporal": _temporal(detail),
            **outcome,
        }
        if record["clase_objetivo"] == record["etiqueta_carpeta"]:
            raise RuntimeError("La carpeta se copió a la clase objetivo.")
        records.append(record)
    counts = Counter(row["clase_objetivo"] for row in records)
    return {
        "nota_evidencia": (
            "La captura con tres registros de infracción no está entre los archivos del proyecto. "
            "Solo se confirma el video cuyo informe guardado coincide con la sanción descrita por el usuario. "
            "Los otros avisos no se asignan a un archivo. La carpeta FALSE no confirma una infracción "
            "y la carpeta TRUE no confirma una aceptación."
        ),
        "videos_en_disco": len(records),
        "conteos": {
            "infraccion_confirmada": counts["infraccion_confirmada"],
            "aceptado_sin_infraccion_observada": counts["aceptado_sin_infraccion_observada"],
            "desconocido": counts["desconocido"],
        },
        "registros": records,
    }


def main() -> None:
    before = default_thresholds()
    protected = {name: (EVAL_DIR / name).read_bytes() for name in PROTECTED_NAMES if (EVAL_DIR / name).is_file()}
    report = _report(ROOT / "data" / "app.db", "f67f80dbd3d7")
    labels = build_labels(
        read_csv(EVAL_DIR / "dataset_inventory.csv"),
        read_csv(EVAL_DIR / "video_features.csv"),
        read_csv(EVAL_DIR / "auditoria_individual.csv"),
        report,
    )
    study = leave_one_video_out(labels["registros"])
    write_outputs(EVAL_DIR, labels, study)
    assert_production_unchanged(before)
    for name, content in protected.items():
        if (EVAL_DIR / name).read_bytes() != content:
            raise RuntimeError(f"Se reescribió {name}.")
    if set(OUTPUT_NAMES).intersection(protected):
        raise RuntimeError("Un resultado nuevo reemplazó un archivo histórico.")
    print(
        f"Videos {labels['videos_en_disco']}. "
        f"Confirmadas {labels['conteos']['infraccion_confirmada']}. "
        f"Aceptadas {labels['conteos']['aceptado_sin_infraccion_observada']}. "
        f"Desconocidas {labels['conteos']['desconocido']}. "
        f"Abstenciones {study['validacion']['abstenciones']}."
    )


if __name__ == "__main__":
    main()
