"""Configuración leída del entorno. Las claves de API no salen del backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BACKEND_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    project_root: Path
    max_upload_mb: int
    max_duration_s: float
    app_token: str
    ai_provider: str
    openai_api_key: str
    openai_vision_model: str
    product_vision_model: str
    product_judge_primary: str
    product_judge_secondary: str
    prompt_model: str
    anthropic_api_key: str
    claude_vision_model: str
    whisper_provider: str
    whisper_model: str
    openai_transcribe_model: str
    tesseract_lang: str
    frontend_dist: Path

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    data = Path(os.environ.get("DATA_DIR", str(PROJECT_ROOT / "data"))).expanduser()
    dist = Path(os.environ.get("FRONTEND_DIST", str(PROJECT_ROOT / "frontend" / "dist")))
    return Settings(
        data_dir=data,
        project_root=PROJECT_ROOT,
        max_upload_mb=int(os.environ.get("MAX_UPLOAD_MB", "400")),
        max_duration_s=float(os.environ.get("MAX_DURATION_S", "300")),
        app_token=os.environ.get("APP_TOKEN", "").strip(),
        ai_provider=os.environ.get("AI_PROVIDER", "none").strip().lower(),
        openai_api_key=os.environ.get("OPENAI_API_KEY", "").strip(),
        openai_vision_model=os.environ.get("OPENAI_VISION_MODEL", "gpt-5.4").strip(),
        product_vision_model=(
            os.environ.get("MARCO_PRODUCT_JUDGE_SECONDARY", "").strip()
            or os.environ.get("MARCO_PRODUCT_VISION_MODEL", "").strip()
            or os.environ.get("OPENAI_VISION_MODEL", "").strip()
            or "gpt-5.4"
        ),
        product_judge_primary=os.environ.get("MARCO_PRODUCT_JUDGE_PRIMARY", "").strip() or "claude-opus-5-6",
        product_judge_secondary=(
            os.environ.get("MARCO_PRODUCT_JUDGE_SECONDARY", "").strip()
            or os.environ.get("MARCO_PRODUCT_VISION_MODEL", "").strip()
            or "gpt-5.4"
        ),
        prompt_model=(
            os.environ.get("MARCO_PROMPT_MODEL", "").strip()
            or os.environ.get("OPENAI_VISION_MODEL", "").strip()
            or "gpt-5.4"
        ),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", "").strip(),
        claude_vision_model=os.environ.get("CLAUDE_VISION_MODEL", "claude-opus-5-6").strip(),
        whisper_provider=os.environ.get("WHISPER_PROVIDER", "none").strip().lower(),
        whisper_model=os.environ.get("WHISPER_MODEL", "small").strip(),
        openai_transcribe_model=os.environ.get("OPENAI_TRANSCRIBE_MODEL", "whisper-1").strip(),
        tesseract_lang=os.environ.get("TESSERACT_LANG", "spa+eng").strip(),
        frontend_dist=dist,
    )


def default_thresholds() -> dict:
    """Umbrales y pesos de la fórmula. Se pueden sustituir desde Ajustes.

    Las unidades están documentadas en app.motion.
    """
    return {
        "sample_fps": 5.0,
        "analysis_max_side": 200,
        "frozen_mad": 0.018,
        "frozen_flow_px_s": 3.0,
        "static_mad": 0.05,
        "static_flow_px_s": 6.5,
        "cut_mad": 0.22,
        "cut_hist": 0.28,
        "cut_mad_soft": 0.10,
        "blip_mad": 0.08,
        "min_finding_s": 1.2,
        "high_hold_s": 3.0,
        "slideshow_min_hold_s": 0.8,
        "slideshow_min_count": 3,
        "black_luma": 18.0,
        "black_std": 12.0,
        "zoom_min_per_s": 0.015,
        "zoom_residual_max": 0.55,
        "aspect_hist_max": 0.50,
        "aspect_border_mad_max": 0.03,
        "aspect_flow_max": 8.0,
        "aspect_full_mad_max": 0.14,
        "loop_hamming_max": 3,
        "w_hold": 35.0,
        "w_ratio": 25.0,
        "w_slideshow": 20.0,
        "w_zoom": 10.0,
        "w_black": 5.0,
        "w_loop": 5.0,
        "sat_hold_s": 4.0,
        "sat_ratio": 0.45,
        "sat_zoom_s": 3.0,
        "sat_black_s": 2.0,
        "gw_visual": 0.50,
        "gw_commercial": 0.15,
        "gw_ai": 0.10,
        "gw_audio": 0.10,
        "allow_external_ai": False,
        "allow_external_transcription": False,
    }
