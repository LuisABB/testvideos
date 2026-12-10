"""Inventario y evaluación local de TRUE/ y FALSE/. No toca los videos ni Ajustes."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import PROJECT_ROOT
from app.dataset_eval import EVAL_DIR, compare_groups, discover, extract_features, inventory_files, validate, write_outputs


def main() -> None:
    true_dir = PROJECT_ROOT / "TRUE"
    false_dir = PROJECT_ROOT / "FALSE"
    print(f"Inventario de {true_dir} y {false_dir}")
    rows = inventory_files(discover(true_dir, false_dir))
    print(f"Archivos registrados: {len(rows)}")
    print("Extrayendo métricas en local. No se envían videos.")
    features = extract_features(rows)
    comparison = compare_groups(features)
    result = validate(features)
    write_outputs(rows, features, comparison, result, EVAL_DIR)
    print(f"Informes en {EVAL_DIR}")
    print(
        "Actual",
        result["actual"]["sensibilidad_false"],
        result["actual"]["especificidad_true"],
    )
    print(
        "Sombra OOF",
        result["sombra_oof"]["sensibilidad_false"],
        result["sombra_oof"]["especificidad_true"],
        result["propuesta"],
    )


if __name__ == "__main__":
    main()
