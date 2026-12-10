"""El pipeline completo sobre TRUE/True y FALSE/False.

Los 18 videos son la cuenta etiquetada. Con tan pocos, el corte de la pose
está en un hueco medido en este mismo conjunto: no es una validación externa.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import PROJECT_ROOT, default_thresholds
from app.media import probe
from app.pipeline import run_analysis

TRUE_DIR = PROJECT_ROOT / "TRUE" / "True"
FALSE_DIR = PROJECT_ROOT / "FALSE" / "False"


def _run(path: Path, tmp_path: Path) -> dict:
    video = probe(path)
    video["id"] = path.stem
    video["filename"] = path.name
    video["parent_id"] = None

    def progress(_value, _label):
        return None

    return run_analysis(
        video,
        f"test-{path.stem[:12]}",
        path,
        [],
        tmp_path / path.stem,
        default_thresholds(),
        progress,
    )


@pytest.mark.parametrize("path", sorted(TRUE_DIR.glob("*.mp4")), ids=lambda path: path.name[:8])
def test_accepted_video_safety_above_80(path: Path, tmp_path: Path):
    report = _run(path, tmp_path)
    safety = 100 - report["global_risk_score"]
    assert safety > 80, (path.name, report["global_risk_score"], report["category"])


@pytest.mark.parametrize("path", sorted(FALSE_DIR.glob("*.mp4")), ids=lambda path: path.name[:8])
def test_penalized_video_safety_below_50(path: Path, tmp_path: Path):
    report = _run(path, tmp_path)
    safety = 100 - report["global_risk_score"]
    assert safety < 50, (path.name, report["global_risk_score"], report["category"])
    assert any(item["type"] == "still_frame" for item in report["findings"])
