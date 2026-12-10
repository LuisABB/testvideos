#!/usr/bin/env python3
"""Reproceso offline Marco 2.1.1-exp (sin llamadas API)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.marco21_ia import configure_ia_logging  # noqa: E402
from app.marco21_ia_reprocess_v211 import write_v211_reports  # noqa: E402


def main() -> int:
    configure_ia_logging()
    payload = write_v211_reports()
    print(
        f"OK 2.1.1-exp | casos={payload['reproceso']['n']} "
        f"inconsistencias={len(payload['inconsistencias'])} "
        f"→ evaluacion/marco21_v211_informe.md"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
