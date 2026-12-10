"""Resultado de moderación indicado por el usuario.

No es una medición de Marco. La fecha solo se guarda si quien informa el
resultado la proporciona.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ACCEPTED_FILENAME = "87a92295413dc441eff85a33f4ef617f.mp4"
PROVENANCE = "indicado por el usuario"
OUTCOME = "aceptado"


def documented_acceptance() -> dict:
    return {
        "archivo": ACCEPTED_FILENAME,
        "resultado_moderacion": OUTCOME,
        "procedencia": PROVENANCE,
        "fecha_resultado": None,
    }


def write_registry(path: Path) -> dict:
    record = documented_acceptance()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def apply_to_analyses(database: Path) -> list[str]:
    """Anota el resultado en los análisis de ese archivo sin tocar el informe medido."""
    if not database.is_file():
        return []
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT a.id, a.report_json
        FROM analyses a
        JOIN videos v ON v.id = a.video_id
        WHERE v.filename = ?
        """,
        (ACCEPTED_FILENAME,),
    ).fetchall()
    note = "Procedencia: indicado por el usuario. Fecha del resultado: desconocida."
    updated = []
    for row in rows:
        before = row["report_json"]
        connection.execute(
            """
            UPDATE analyses
            SET moderation_outcome = ?, moderation_note = ?
            WHERE id = ?
            """,
            (OUTCOME, note, row["id"]),
        )
        after = connection.execute("SELECT report_json FROM analyses WHERE id = ?", (row["id"],)).fetchone()
        if after["report_json"] != before:
            connection.rollback()
            connection.close()
            raise RuntimeError("El informe medido cambió al anotar la moderación.")
        updated.append(row["id"])
    connection.commit()
    connection.close()
    return updated
