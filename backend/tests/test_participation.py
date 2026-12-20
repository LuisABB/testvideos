"""Movimiento real frente a una foto con zoom. No usa los videos de la cuenta."""

from __future__ import annotations

import cv2
import numpy as np

from app.config import default_thresholds
from app.motion import analyze_video
from app.participation import _still_risk, assess, presenter_is_real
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


def _pose_pair(motion, scale_a, scale_b, kind="local", hand_a=None, hand_b=None):
    return {
        "motion": motion,
        "kind": kind,
        "scale_a": scale_a,
        "scale_b": scale_b,
        "hand_a": hand_a,
        "hand_b": hand_b,
    }


def test_still_presenter_is_not_rescued_by_tiny_watch_dial_poses():
    pairs = [
        _pose_pair(0.052, 0.76, 0.74, kind="global"),
        _pose_pair(0.074, 0.74, 0.78, kind="global"),
        _pose_pair(0.065, 0.78, 0.73, kind="global"),
        _pose_pair(0.197, 0.04, 0.08),
        _pose_pair(0.418, 0.08, 0.03),
        _pose_pair(0.506, 0.05, 0.11),
        _pose_pair(0.138, 0.11, 0.06),
    ]
    hands = [{"motion": 0.40, "scale_a": 0.06, "scale_b": 0.06}] * 3
    decision = presenter_is_real(pairs, hands)
    assert decision["pose_fallback"] is False
    assert decision["person_pose_pairs"] == 3
    assert decision["real_presenter_motion"] is False
    assert decision["pose_motion_median"] < 0.09
    still = _still_risk(15.0, frozen_s=0.75, global_s=6.5, local_s=3.2, real=False)
    assert still >= 62


def test_presenter_still_then_moving_locally_counts_as_real():
    pairs = [
        _pose_pair(0.017, 0.25, 0.26, kind="global"),
        _pose_pair(0.021, 0.26, 0.25, kind="global"),
        _pose_pair(0.020, 0.25, 0.27, kind="global"),
        _pose_pair(0.031, 0.27, 0.28, kind="global"),
        _pose_pair(0.288, 0.145, 0.140, kind="local"),
        # El mismo cuerpo gira y el hombro baja un poco de 0,12.
        _pose_pair(0.206, 0.140, 0.116, kind="local"),
    ]
    decision = presenter_is_real(pairs, [])
    assert decision["pose_motion_median"] < 0.09
    assert decision["local_pose_bursts"] >= 2
    assert decision["real_presenter_motion"] is True


def test_wrist_closeup_without_person_sized_poses_keeps_the_old_rule():
    pairs = [
        _pose_pair(0.279, 0.028, 0.003, hand_a=0.42, hand_b=0.42),
        _pose_pair(0.359, 0.003, 0.016, hand_a=0.42, hand_b=0.44),
        _pose_pair(0.244, 0.011, 0.001, kind="global"),
        _pose_pair(0.235, 0.001, 0.007, kind="global"),
    ]
    decision = presenter_is_real(pairs, [{"motion": 0.01, "scale_a": 0.42, "scale_b": 0.42}] * 2)
    assert decision["pose_fallback"] is True
    assert decision["person_pose_pairs"] == 0
    assert decision["real_presenter_motion"] is True


def test_small_pose_counts_when_a_real_hand_is_in_both_frames():
    pairs = [
        _pose_pair(0.02, 0.40, 0.41, kind="global"),
        _pose_pair(0.03, 0.41, 0.39, kind="global"),
        _pose_pair(0.22, 0.05, 0.06, hand_a=0.18, hand_b=0.20),
        _pose_pair(0.19, 0.06, 0.04, hand_a=0.20, hand_b=0.17),
    ]
    decision = presenter_is_real(pairs, [])
    assert decision["pose_fallback"] is False
    assert len(decision["pose_moves"]) == 4
    assert decision["real_presenter_motion"] is True


def test_mixed_person_and_tiny_pose_pair_is_ignored():
    pairs = [
        _pose_pair(0.02, 0.50, 0.48, kind="global"),
        _pose_pair(0.03, 0.48, 0.51, kind="global"),
        _pose_pair(0.55, 0.50, 0.04, kind="local"),
    ]
    decision = presenter_is_real(pairs, [])
    assert decision["pose_moves"] == [0.02, 0.03]
    assert decision["local_pose_bursts"] == 0
    assert decision["real_presenter_motion"] is False
