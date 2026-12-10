"""Escribe la comparación experimental. No toca los reportes históricos."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.dataset_eval import EVAL_DIR
from app.signal_study import write_study


def main() -> None:
    result = write_study(
        EVAL_DIR,
        EVAL_DIR / "video_features.csv",
        EVAL_DIR / "confusion_matrix.csv",
        EVAL_DIR / "validation_results.json",
        EVAL_DIR / "auditoria_individual.csv",
    )
    print(f"Filas {result['filas']}. Caso apartado: {result['aceptado']}")


if __name__ == "__main__":
    main()
