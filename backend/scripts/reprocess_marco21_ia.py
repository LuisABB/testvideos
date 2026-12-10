"""Reprocesa análisis IA en disco. NO llama a OpenAI ni Claude."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import default_thresholds
from app.marco21_ia import configure_ia_logging
from app.marco21_ia_reprocess import write_offline_reports
import logging

log = logging.getLogger("marco21.ia.reprocess.runner")


def main() -> None:
    configure_ia_logging()
    before = default_thresholds()
    result = write_offline_reports()
    phase3 = result["fase3"]
    phase4 = result["fase4"]
    log.info(
        "Listo offline | fase3 solo_pen=%s | fase4 acuerdo=%s comparables=%s",
        phase3["solo_penalizados"],
        phase4["acuerdo"],
        phase4["campos_comparables"],
    )
    assert default_thresholds() == before
    log.info("Umbrales 2.0.0 intactos. Ver evaluacion/marco21_ia_diagnostico.md")


if __name__ == "__main__":
    main()
