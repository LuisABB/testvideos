"""Persistencia de videos, análisis y fotos de referencia."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings
from app.db import _lock, connect, rows_to_dicts


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def video_dir(video_id: str) -> Path:
    root = (get_settings().data_dir / "videos").resolve()
    path = (root / video_id).resolve()
    if path != root and root not in path.parents:
        raise ValueError("Identificador no válido.")
    return path


def analysis_dir(analysis_id: str) -> Path:
    root = (get_settings().data_dir / "analyses").resolve()
    path = (root / analysis_id).resolve()
    if path != root and root not in path.parents:
        raise ValueError("Identificador no válido.")
    return path


def reference_dir() -> Path:
    path = get_settings().data_dir / "references"
    path.mkdir(parents=True, exist_ok=True)
    return path


def insert_video(record: dict) -> None:
    with _lock, connect() as conn:
        conn.execute(
            """
            INSERT INTO videos (
                id, filename, stored_name, parent_id, sha256, duration_s, width, height,
                fps, has_audio, video_codec, audio_codec, size_bytes, aspect, created_at
            ) VALUES (
                :id, :filename, :stored_name, :parent_id, :sha256, :duration_s, :width, :height,
                :fps, :has_audio, :video_codec, :audio_codec, :size_bytes, :aspect, :created_at
            )
            """,
            record,
        )


def list_videos() -> list[dict]:
    with _lock, connect() as conn:
        rows = conn.execute("SELECT * FROM videos ORDER BY created_at DESC").fetchall()
    return rows_to_dicts(rows)


def get_video(video_id: str) -> dict | None:
    with _lock, connect() as conn:
        row = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
    return dict(row) if row else None


def create_analysis(analysis_id: str, video_id: str) -> None:
    with _lock, connect() as conn:
        conn.execute(
            """
            INSERT INTO analyses (id, video_id, status, progress, stage, created_at)
            VALUES (?, ?, 'running', 0, 'En cola', ?)
            """,
            (analysis_id, video_id, now()),
        )


def update_analysis(analysis_id: str, **fields) -> None:
    if not fields:
        return
    columns = ", ".join(f"{key} = ?" for key in fields)
    with _lock, connect() as conn:
        conn.execute(
            f"UPDATE analyses SET {columns} WHERE id = ?",
            (*fields.values(), analysis_id),
        )


def get_analysis(analysis_id: str) -> dict | None:
    with _lock, connect() as conn:
        row = conn.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
    if row is None:
        return None
    payload = dict(row)
    if payload.get("report_json"):
        payload["report"] = json.loads(payload["report_json"])
    else:
        payload["report"] = None
    return payload


def latest_analysis(video_id: str) -> dict | None:
    with _lock, connect() as conn:
        row = conn.execute(
            "SELECT * FROM analyses WHERE video_id = ? ORDER BY created_at DESC LIMIT 1",
            (video_id,),
        ).fetchone()
    if row is None:
        return None
    payload = dict(row)
    payload["report"] = json.loads(payload["report_json"]) if payload.get("report_json") else None
    return payload


def list_analyses() -> list[dict]:
    with _lock, connect() as conn:
        rows = conn.execute("SELECT * FROM analyses ORDER BY created_at DESC").fetchall()
    items = []
    for row in rows:
        payload = dict(row)
        payload["report"] = json.loads(payload["report_json"]) if payload.get("report_json") else None
        items.append(payload)
    return items


def add_reference(record: dict) -> None:
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO product_refs (id, label, stored_name, created_at) VALUES (:id, :label, :stored_name, :created_at)",
            record,
        )


def list_references() -> list[dict]:
    with _lock, connect() as conn:
        rows = conn.execute("SELECT * FROM product_refs ORDER BY created_at DESC").fetchall()
    return rows_to_dicts(rows)


def get_reference(ref_id: str) -> dict | None:
    with _lock, connect() as conn:
        row = conn.execute("SELECT * FROM product_refs WHERE id = ?", (ref_id,)).fetchone()
    return dict(row) if row else None


def delete_reference(ref_id: str) -> bool:
    record = get_reference(ref_id)
    if not record:
        return False
    path = reference_dir() / record["stored_name"]
    if path.is_file():
        path.unlink()
    with _lock, connect() as conn:
        conn.execute("DELETE FROM product_refs WHERE id = ?", (ref_id,))
    return True


def delete_video(video_id: str) -> bool:
    video = get_video(video_id)
    if not video:
        return False
    with _lock, connect() as conn:
        analyses = conn.execute("SELECT id FROM analyses WHERE video_id = ?", (video_id,)).fetchall()
        conn.execute("DELETE FROM analyses WHERE video_id = ?", (video_id,))
        conn.execute("DELETE FROM videos WHERE id = ?", (video_id,))
    folder = video_dir(video_id)
    if folder.is_dir():
        shutil.rmtree(folder)
    for row in analyses:
        folder = analysis_dir(row["id"])
        if folder.is_dir():
            shutil.rmtree(folder)
    return True


def delete_all() -> None:
    root = get_settings().data_dir
    if root.exists():
        shutil.rmtree(root)
    from app.db import init_db

    init_db()
