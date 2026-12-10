"""Movimiento real frente a una foto con zoom. No usa los videos de la cuenta."""

from __future__ import annotations

import cv2
import numpy as np

from app.config import default_thresholds
from app.motion import analyze_video
from app.participation import assess
from tests.test_motion import _write_mp4, blank, draw_watch


def test_moving_object_is_not_scored_as_a_still_frame(tmp_path):
    frames = []
    for index in range(25 * 5):
        image = blank(w=320, h=480)
        cv2.ellipse(image, (40 + (index * 3) % 240, 80 + (index * 2) % 300), (70, 90), 0, 0, 360, (40, 180, 220), -1)
        frames.append(image)
    path = tmp_path / "movimiento.mp4"
    _write_mp4(path, frames, fps=25)
    result, _samples = analyze_video(str(path), default_thresholds())
    part = result["participation"]
    assert part["available"] is True
    assert part["real_presenter_motion"] is False
    assert part["still_frame_risk"] == 0
    assert result["category"] == "sin_alertas_importantes"
    assert not any(item["type"] == "still_frame" for item in result["findings"])


def test_digital_zoom_of_a_photo_is_still_frame_content(tmp_path):
    base = draw_watch(blank(w=320, h=480, color=(50, 40, 30)), (200, 180, 90))
    cv2.rectangle(base, (20, 30), (80, 160), (20, 20, 20), -1)
    cv2.putText(base, "CURREN", (90, 420), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (230, 230, 230), 2, cv2.LINE_AA)
    frames = []
    for index in range(25 * 6):
        scale = 1.0 + index * 0.004
        matrix = cv2.getRotationMatrix2D((160, 240), 0, scale)
        frames.append(cv2.warpAffine(base, matrix, (320, 480), borderMode=cv2.BORDER_REPLICATE))
    path = tmp_path / "zoom.mp4"
    _write_mp4(path, frames, fps=25)
    part = assess(str(path))
    assert part["real_presenter_motion"] is False
    assert part["still_frame_risk"] > 50
    assert part["global_motion_s"] + part["frozen_s"] > part["local_motion_s"]
