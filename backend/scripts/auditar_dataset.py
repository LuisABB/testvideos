"""Completa la auditoría por video. No reescribe los MP4 ni Ajustes."""

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.dataset_audit import audit_rows, collect_details, comparison_rows, read_csv, write_audit
from app.dataset_eval import EVAL_DIR


def moderation_by_filename() -> dict[str, str]:
    database = ROOT / "data" / "app.db"
    if not database.is_file():
        return {}
    connection = sqlite3.connect(database)
    rows = connection.execute(
        "SELECT v.filename, a.moderation_outcome FROM videos v JOIN analyses a ON a.video_id = v.id"
    ).fetchall()
    connection.close()
    found = {}
    for filename, outcome in rows:
        found[filename] = outcome or "pendiente"
    return found


def main() -> None:
    features = read_csv(EVAL_DIR / "video_features.csv")
    inventory = read_csv(EVAL_DIR / "dataset_inventory.csv")
    print(f"Auditando {len(features)} filas en local")
    details = collect_details(features, moderation_by_filename())
    rows = audit_rows(features, inventory, details)
    write_audit(EVAL_DIR, rows, comparison_rows(features), features)
    print(f"Filas de auditoría: {len(rows)}")


if __name__ == "__main__":
    main()
