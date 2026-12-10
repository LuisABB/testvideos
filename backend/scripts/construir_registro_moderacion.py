"""Construye el índice visual y el registro de moderación. No toca los MP4 ni los informes viejos."""

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.acceptance_registry import audit_records, build_registry, file_sha256, predictor_status, read_csv, write_registry
from app.config import PROJECT_ROOT
from app.dataset_eval import EVAL_DIR


def analysis_dates(database: Path) -> dict[str, str]:
    if not database.is_file():
        return {}
    connection = sqlite3.connect(database)
    rows = connection.execute(
        """
        SELECT v.filename, a.finished_at
        FROM videos v
        JOIN analyses a ON a.video_id = v.id
        WHERE a.finished_at IS NOT NULL AND a.report_json IS NOT NULL
        """
    ).fetchall()
    connection.close()
    found: dict[str, str] = {}
    for filename, finished in rows:
        current = found.get(filename)
        if current is None or finished > current:
            found[filename] = finished
    return found


def finished_analyses(database: Path) -> list[dict]:
    if not database.is_file():
        return []
    connection = sqlite3.connect(database)
    rows = connection.execute(
        """
        SELECT v.filename, a.id, a.finished_at, a.report_json
        FROM videos v
        JOIN analyses a ON a.video_id = v.id
        WHERE a.status = 'done' AND a.report_json IS NOT NULL
        """
    ).fetchall()
    connection.close()
    linked = []
    for filename, analysis_id, finished, report_json in rows:
        version = None
        if report_json:
            version = json.loads(report_json).get("detector_version")
        linked.append(
            {
                "archivo": filename,
                "id_analisis": analysis_id,
                "fecha": finished,
                "version_detector": version,
                "tiene_informe": True,
            }
        )
    return linked


def current_hashes(inventory: list[dict]) -> dict[str, str]:
    found = {}
    for item in inventory:
        route = item.get("ruta_relativa") or ""
        digest = file_sha256(PROJECT_ROOT / route)
        if digest:
            found[Path(route).name] = digest
    return found


def main() -> None:
    evidence_path = EVAL_DIR / "moderacion_documentada.json"
    evidence = [json.loads(evidence_path.read_text(encoding="utf-8"))] if evidence_path.is_file() else []
    inventory = read_csv(EVAL_DIR / "dataset_inventory.csv")
    records = build_registry(
        inventory,
        read_csv(EVAL_DIR / "video_features.csv"),
        read_csv(EVAL_DIR / "auditoria_individual.csv"),
        read_csv(EVAL_DIR / "bucles_experimentales.csv"),
        evidence,
        analysis_dates(ROOT / "data" / "app.db"),
        finished_analyses(ROOT / "data" / "app.db"),
        current_hashes(inventory),
    )
    status = predictor_status(records, independent_validation=False)
    write_registry(EVAL_DIR, records, status)
    issues = audit_records(records)
    print(f"Registros {len(records)}. Estado {status['estado']}. Reales {status['resultados_reales']}.")
    print("Auditoría: " + ("; ".join(issues) if issues else "sin hallazgos."))


if __name__ == "__main__":
    main()
