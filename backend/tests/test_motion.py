"""Pruebas del detector con secuencias sintéticas y con MP4 reales."""

from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.config import default_thresholds
from app.motion import FrameSample, VideoError, analyze_samples, analyze_video, _center_hist, _color_hist, _gray_hist

FPS = 5.0


def sample_from_bgr(frame: np.ndarray, t: float) -> FrameSample:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return FrameSample(
        t=t,
        gray=gray,
        luma_mean=float(gray.mean()),
        luma_std=float(gray.std()),
        gray_hist=_gray_hist(gray),
        color_hist=_color_hist(frame),
        center_hist=_center_hist(frame),
    )


def samples_from(frames: list[np.ndarray], fps: float = FPS) -> list[FrameSample]:
    return [sample_from_bgr(frame, index / fps) for index, frame in enumerate(frames)]


def blank(w: int = 160, h: int = 240, color: tuple[int, int, int] = (30, 30, 36)) -> np.ndarray:
    image = np.zeros((h, w, 3), np.uint8)
    image[:] = color
    return image


def draw_watch(image: np.ndarray, dial: tuple[int, int, int]) -> np.ndarray:
    out = image.copy()
    h, w = out.shape[:2]
    center = (w // 2, h // 2)
    radius = min(w, h) // 6
    cv2.circle(out, center, radius, dial, -1)
    cv2.circle(out, center, radius, (15, 15, 15), 2)
    cv2.line(out, center, (center[0], center[1] - radius + 6), (20, 20, 20), 2)
    cv2.line(out, center, (center[0] + radius - 8, center[1]), (20, 20, 20), 2)
    return out


def test_frozen_photo_is_high_risk():
    frame = draw_watch(blank(), (40, 170, 210))
    result = analyze_samples(samples_from([frame] * 30), duration=30 / FPS)
    assert result["category"] == "riesgo_alto"
    assert result["longest_low_variation_s"] >= 4.5
    kinds = {item["type"] for item in result["findings"]}
    assert "frozen" in kinds or "static" in kinds
    assert result["real_motion_s"] < 0.5
    assert "score_formula" in result and "duración_máxima" in result["score_formula"]


def test_continuous_motion_has_no_static_alert():
    frames = []
    for index in range(30):
        image = blank()
        x = 30 + index * 4
        cv2.ellipse(image, (x, 130), (48, 70), 0, 0, 360, (50, 190, 230), -1)
        frames.append(image)
    result = analyze_samples(samples_from(frames), duration=30 / FPS)
    assert result["category"] == "sin_alertas_importantes"
    assert result["slideshow"] is False
    assert not any(item["severity"] in ("alto", "revisar") for item in result["findings"])
    assert result["real_motion_s"] > 4.0


def test_scene_cuts_are_not_real_motion():
    frames = []
    for shot, color, direction in (
        (0, (40, 40, 90), 1),
        (1, (40, 90, 40), -1),
        (2, (90, 50, 40), 1),
    ):
        for index in range(12):
            image = blank(color=color)
            x = 40 + index * 8 * direction
            if direction < 0:
                x = 120 - index * 8
            cv2.ellipse(image, (int(x), 120), (36, 52), 0, 0, 360, (230, 230, 230), -1)
            frames.append(image)
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    assert result["cut_count"] >= 2
    assert result["slideshow"] is False
    assert result["category"] != "riesgo_alto"
    assert result["real_motion_s"] > result["cut_s"]
    assert not any(item["type"] in ("frozen", "static", "slideshow") for item in result["findings"])


def test_slideshow_is_not_counted_as_motion():
    colors = [(180, 80, 40), (40, 80, 180), (80, 180, 40), (180, 180, 40)]
    frames = []
    for color in colors:
        still = draw_watch(blank(color=color), (230, 230, 230))
        frames.extend([still] * 10)
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    assert result["slideshow"] is True
    assert result["category"] == "riesgo_alto"
    assert result["cut_count"] >= 3
    assert result["real_motion_s"] < 0.35 * result["duration_s"]
    assert any(item["type"] == "slideshow" for item in result["findings"])


def test_black_screen_segment():
    frames = []
    moving = []
    for index in range(10):
        image = blank()
        cv2.ellipse(image, (30 + index * 10, 120), (40, 56), 0, 0, 360, (200, 200, 200), -1)
        moving.append(image)
    frames.extend(moving)
    frames.extend([np.zeros((240, 160, 3), np.uint8)] * 16)
    frames.extend(moving)
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    blacks = [item for item in result["findings"] if item["type"] == "black"]
    assert blacks, result["interval_counts"]
    assert blacks[0]["end_s"] - blacks[0]["start_s"] >= 2.0
    assert blacks[0]["metric_formula"]


def test_digital_zoom_on_still():
    base = draw_watch(blank(color=(50, 40, 30)), (200, 180, 90))
    cv2.rectangle(base, (10, 10), (40, 80), (20, 20, 20), -1)
    frames = [base]
    current = base
    for _index in range(16):
        matrix = cv2.getRotationMatrix2D((80, 120), 0, 1.12)
        current = cv2.warpAffine(current, matrix, (160, 240), borderMode=cv2.BORDER_REPLICATE)
        frames.append(current)
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    kinds = {item["type"] for item in result["findings"]}
    assert "zoom" in kinds, result["interval_counts"]
    assert result["category"] in ("riesgo_alto", "revisar")
    assert result["low_variation_s"] > 2.0


def test_end_card_static_logo():
    frames = []
    for index in range(16):
        image = blank()
        cv2.ellipse(image, (30 + index * 6, 140), (42, 60), 0, 0, 360, (210, 180, 80), -1)
        frames.append(image)
    card = blank(color=(12, 12, 12))
    cv2.rectangle(card, (40, 90), (120, 150), (230, 230, 230), -1)
    frames.extend([card] * 18)
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    endings = [item for item in result["findings"] if item["type"] in ("end_card", "frozen", "static", "black")]
    assert endings
    assert any(item["end_s"] > result["duration_s"] * 0.75 for item in endings)


def test_watch_appearance_changes_between_frames():
    frames = [draw_watch(blank(), (30, 170, 220))] * 12
    frames += [draw_watch(blank(), (40, 40, 210))] * 12
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    changes = [item for item in result["findings"] if item["type"] == "aspect_change"]
    assert changes, result["interval_counts"]
    assert "auténtico" not in changes[0]["reason"].lower()
    assert changes[0]["severity"] == "revisar"


def test_loop_of_a_moving_cycle():
    cycle = []
    for index in range(8):
        image = blank()
        cv2.circle(image, (24 + index * 16, 70 + (index % 3) * 30), 22, (20, 200, 255), -1)
        cycle.append(image)
    frames = cycle * 3
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    assert any(item["type"] == "loop" for item in result["findings"]), result["interval_counts"]


def test_short_hold_is_not_an_alert():
    frames = []
    for index in range(20):
        image = blank()
        cv2.ellipse(image, (30 + index * 5, 120), (40, 58), 0, 0, 360, (180, 180, 180), -1)
        frames.append(image)
    still = frames[-1]
    frames.extend([still] * 3)
    for index in range(10):
        image = blank()
        cv2.ellipse(image, (40 + index * 8, 100), (40, 58), 0, 0, 360, (180, 180, 180), -1)
        frames.append(image)
    result = analyze_samples(samples_from(frames), duration=len(frames) / FPS)
    assert not any(item["type"] in ("frozen", "static") for item in result["findings"])


def _write_mp4(path: Path, frames: list[np.ndarray], fps: int = 25) -> None:
    height, width = frames[0].shape[:2]
    command = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    assert process.stdin is not None
    for frame in frames:
        process.stdin.write(frame.tobytes())
    process.stdin.close()
    assert process.wait() == 0


def test_mp4_static_photo_and_corrupt(tmp_path: Path):
    frame = draw_watch(blank(w=360, h=640, color=(24, 28, 36)), (50, 160, 200))
    path = tmp_path / "estatica.mp4"
    _write_mp4(path, [frame] * (25 * 6), fps=25)
    digest_before = path.read_bytes()
    result, _samples = analyze_video(str(path), default_thresholds())
    assert path.read_bytes() == digest_before
    assert result["category"] == "riesgo_alto"
    assert result["longest_low_variation_s"] >= 4.5

    corrupt = tmp_path / "roto.mp4"
    corrupt.write_bytes(b"esto no es un mp4" + bytes(range(256)))
    with pytest.raises(VideoError):
        analyze_video(str(corrupt), default_thresholds())


def test_mp4_motion_slideshow_black_and_silent_track(tmp_path: Path):
    motion = []
    for index in range(25 * 5):
        image = blank(w=320, h=480)
        cv2.ellipse(image, (30 + index * 2, 60 + index), (70, 90), 0, 0, 360, (40, 180, 220), -1)
        motion.append(image)
    motion_path = tmp_path / "movimiento.mp4"
    _write_mp4(motion_path, motion, fps=25)
    motion_result, _ = analyze_video(str(motion_path), default_thresholds())
    assert motion_result["category"] == "sin_alertas_importantes"

    slides = []
    palette = [(160, 70, 40), (40, 70, 160), (50, 140, 60), (140, 140, 50)]
    for color in palette:
        still = draw_watch(blank(w=320, h=480, color=color), (240, 240, 240))
        slides.extend([still] * 50)
        next_color = palette[(palette.index(color) + 1) % len(palette)]
        nxt = draw_watch(blank(w=320, h=480, color=next_color), (240, 240, 240))
        if color != palette[-1]:
            for step in range(1, 6):
                slides.append(cv2.addWeighted(still, 1 - step / 5, nxt, step / 5, 0))
    slide_path = tmp_path / "diapositivas.mp4"
    _write_mp4(slide_path, slides, fps=25)
    slide_result, _ = analyze_video(str(slide_path), default_thresholds())
    assert slide_result["slideshow"] is True
    assert slide_result["category"] == "riesgo_alto"
    assert slide_result["real_motion_s"] < 0.4 * slide_result["duration_s"]

    black_frames = motion[:40] + [np.zeros((480, 320, 3), np.uint8)] * 80 + motion[:40]
    black_path = tmp_path / "negro.mp4"
    _write_mp4(black_path, black_frames, fps=25)
    black_result, _ = analyze_video(str(black_path), default_thresholds())
    assert any(item["type"] == "black" and item["end_s"] - item["start_s"] >= 2 for item in black_result["findings"])
