"""Anota la moderación indicada y mide bucles en sombra. No toca los MP4."""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.dataset_eval import EVAL_DIR
from app.loop_shadow import shadow_rows, write_shadow
from app.moderation_record import apply_to_analyses, write_registry


def main() -> None:
    record = write_registry(EVAL_DIR / "moderacion_documentada.json")
    updated = apply_to_analyses(ROOT / "data" / "app.db")
    features = list(csv.DictReader((EVAL_DIR / "video_features.csv").open(encoding="utf-8")))
    print(f"Moderación {record['resultado_moderacion']} en {record['archivo']}. Análisis anotados: {len(updated)}")
    rows = shadow_rows(features)
    write_shadow(EVAL_DIR, rows)
    print(f"Bucles medidos: {sum(row['bucle_detectado'] == 'sí' for row in rows)}")


if __name__ == "__main__":
    main()
