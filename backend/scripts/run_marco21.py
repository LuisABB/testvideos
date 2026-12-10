"""Ejecuta fases 0→E de Marco 2.1 (proxy OpenCV por defecto, sin red)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import default_thresholds
from app.marco21_analysis import run_phase_a, run_phase_b
from app.marco21_compare import write_indices, write_phases_cd
from app.penalty_cases import write_phase0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-openai", action="store_true", help="Intenta OpenAI si hay clave y allow.")
    parser.add_argument("--phase", default="all", choices=["0", "A", "B", "C", "D", "E", "all"])
    args = parser.parse_args()
    force_proxy = not args.with_openai
    before = default_thresholds()
    if args.phase in {"0", "all"}:
        reg = write_phase0()
        print("Fase 0", reg["conteos"])
    if args.phase in {"A", "all"}:
        a = run_phase_a(force_proxy=force_proxy)
        print("Fase A", sum(1 for item in a["resultados"] if item["estado"] == "analizado"), "analizados")
    if args.phase in {"B", "all"}:
        b = run_phase_b(force_proxy=force_proxy)
        print("Fase B", len(b["resultados"]), "TRUE")
    if args.phase in {"C", "D", "all"}:
        cd = write_phases_cd()
        print("Fase C/D", "ok", "hipótesis", len(cd["hipotesis"]["hipotesis"]))
    if args.phase in {"E", "all"}:
        idx = write_indices()
        print("Fase E", idx["calibracion"], "casos", len(idx["casos"]))
    assert default_thresholds() == before
    print("Umbrales 2.0.0 intactos.")


if __name__ == "__main__":
    main()
