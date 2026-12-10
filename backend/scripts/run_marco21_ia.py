"""Investigación visual real Marco 2.1: TRUE → FALSE → comparación → dual.

Sin fallback OpenCV. Aborta si faltan claves.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import default_thresholds
from app.marco21_ia import (
    MultimodalRequiredError,
    archive_opencv_outputs,
    configure_ia_logging,
    require_claude,
    require_openai,
    run_phase1_true_openai,
    run_phase2_false_openai,
)
from app.marco21_ia_compare import run_phase4_dual, write_phase3
from app.penalty_cases import write_phase0
import logging

log = logging.getLogger("marco21.ia.runner")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--phase",
        default="all",
        choices=["archive", "1", "2", "3", "4", "all"],
    )
    parser.add_argument(
        "--multimodal",
        action="store_true",
        default=True,
        help="Exige proveedor multimodal (por defecto activo).",
    )
    parser.add_argument(
        "--skip-dual",
        action="store_true",
        help="Omite Fase 4 (Claude).",
    )
    args = parser.parse_args()
    configure_ia_logging()
    before = default_thresholds()
    log.info("Marco 2.1 IA | phase=%s skip_dual=%s", args.phase, args.skip_dual)

    if args.phase in {"archive", "all"}:
        moved = archive_opencv_outputs()
        log.info("Archivo OpenCV: %s ítems", len(moved["moved"]))
        write_phase0()
        log.info("Registro 7 IDs OK")

    try:
        if args.phase in {"1", "all"}:
            require_openai(multimodal=True)
            payload = run_phase1_true_openai()
            log.info("Resumen Fase 1 TRUE: %s videos", payload["perfil_grupo"]["n"])
        if args.phase in {"2", "all"}:
            require_openai(multimodal=True)
            payload = run_phase2_false_openai()
            analyzed = sum(1 for item in payload["resultados"] if item.get("estado") == "analizado")
            log.info("Resumen Fase 2 FALSE: %s analizados", analyzed)
        if args.phase in {"3", "all"}:
            comparison = write_phase3()
            log.info(
                "Resumen Fase 3 | solo_apr=%s solo_pen=%s",
                comparison["solo_aprobados"],
                comparison["solo_penalizados"],
            )
        if args.phase in {"4", "all"} and not args.skip_dual:
            require_claude(multimodal=True)
            dual = run_phase4_dual()
            log.info("Resumen Fase 4 acuerdo=%s", dual["tasa_acuerdo_campos"])
        elif args.phase in {"4", "all"} and args.skip_dual:
            log.info("Fase 4 omitida (--skip-dual)")
    except MultimodalRequiredError as exc:
        log.error("ABORTADO: %s", exc)
        assert default_thresholds() == before
        raise SystemExit(2) from exc

    assert default_thresholds() == before
    log.info("Listo. Umbrales 2.0.0 intactos.")


if __name__ == "__main__":
    main()
