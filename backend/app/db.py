"""SQLite local. Un archivo en DATA_DIR; se puede borrar entero desde la interfaz."""

from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any

from app.config import default_thresholds, get_settings

_lock = threading.Lock()


def connect() -> sqlite3.Connection:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.data_dir / "app.db", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with _lock, connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS videos (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                parent_id TEXT,
                sha256 TEXT,
                duration_s REAL,
                width INTEGER,
                height INTEGER,
                fps REAL,
                has_audio INTEGER,
                video_codec TEXT,
                audio_codec TEXT,
                size_bytes INTEGER,
                aspect TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                video_id TEXT NOT NULL,
                status TEXT NOT NULL,
                progress REAL NOT NULL DEFAULT 0,
                stage TEXT,
                error TEXT,
                report_json TEXT,
                created_at TEXT NOT NULL,
                finished_at TEXT,
                moderation_outcome TEXT NOT NULL DEFAULT 'pendiente',
                moderation_note TEXT,
                moderation_updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS product_refs (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        columns = [info[1] for info in conn.execute("PRAGMA table_info(videos)").fetchall()]
        if columns and "aspect" not in columns:
            conn.execute("ALTER TABLE videos ADD COLUMN aspect TEXT")
        analysis_columns = [info[1] for info in conn.execute("PRAGMA table_info(analyses)").fetchall()]
        if analysis_columns and "moderation_outcome" not in analysis_columns:
            conn.execute(
                "ALTER TABLE analyses ADD COLUMN moderation_outcome TEXT NOT NULL DEFAULT 'pendiente'"
            )
        if analysis_columns and "moderation_note" not in analysis_columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN moderation_note TEXT")
        if analysis_columns and "moderation_updated_at" not in analysis_columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN moderation_updated_at TEXT")
        row = conn.execute("SELECT value FROM settings WHERE key = 'thresholds'").fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES ('thresholds', ?)",
                (json.dumps(default_thresholds()),),
            )


def get_thresholds() -> dict:
    base = default_thresholds()
    with _lock, connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = 'thresholds'").fetchone()
    if row:
        stored = json.loads(row["value"])
        base.update(stored)
    return base


def save_thresholds(patch: dict) -> dict:
    current = get_thresholds()
    allowed = set(default_thresholds())
    for key, value in patch.items():
        if key not in allowed:
            continue
        if isinstance(default_thresholds()[key], bool):
            current[key] = bool(value)
        elif isinstance(default_thresholds()[key], float):
            current[key] = float(value)
        else:
            current[key] = value
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('thresholds', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(current),),
        )
    return current


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]
