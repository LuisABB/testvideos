"""Fase 0 de Marco 2.1: registra los 7 IDs y el mapa de alias sin tocar producción."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import default_thresholds
from app.penalty_cases import write_phase0


def main() -> None:
    before = default_thresholds()
    registry = write_phase0()
    assert default_thresholds() == before
    print(
        f"Avisos {registry['conteos']['avisos']}. "
        f"Con MP4 {registry['conteos']['con_mp4_local']}. "
        f"Sin fuente {registry['conteos']['sin_video_fuente']}."
    )


if __name__ == "__main__":
    main()
