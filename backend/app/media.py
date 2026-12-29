"""Lectura del archivo: metadatos, miniaturas y fotogramas de evidencia.

El video original solo se lee. Las miniaturas y las capturas son archivos nuevos.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np

from app.motion import VideoError


def _run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def _rate(value: str | None) -> float:
    if not value or value in {"0/0", "N/A"}:
        return 0.0
    if "/" in value:
        num, den = value.split("/", 1)
        den_f = float(den)
        return float(num) / den_f if den_f else 0.0
    try:
        return float(value)
    except ValueError:
        return 0.0


def probe(path: Path) -> dict:
    result = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise VideoError(
            "FFprobe no pudo leer el archivo. Puede estar corrupto, incompleto o en un contenedor no admitido."
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise VideoError("La información del archivo no tiene un formato válido.") from exc
    videos = [stream for stream in payload.get("streams", []) if stream.get("codec_type") == "video"]
    audios = [stream for stream in payload.get("streams", []) if stream.get("codec_type") == "audio"]
    if not videos:
        raise VideoError("El archivo no contiene una pista de video.")
    video = videos[0]
    audio = audios[0] if audios else None
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    fps = _rate(video.get("avg_frame_rate")) or _rate(video.get("r_frame_rate"))
    duration = float(payload.get("format", {}).get("duration") or video.get("duration") or 0)
    if width < 2 or height < 2 or duration <= 0:
        raise VideoError("El video no tiene duración o resolución utilizables.")
    divisor = math.gcd(width, height) or 1
    return {
        "duration_s": round(duration, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 3) if fps else None,
        "aspect": f"{width // divisor}:{height // divisor}",
        "has_audio": audio is not None,
        "video_codec": video.get("codec_name") or "",
        "audio_codec": audio.get("codec_name") if audio else "",
        "size_bytes": int(payload.get("format", {}).get("size") or path.stat().st_size),
    }


def ensure_decodable(path: Path) -> None:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        raise VideoError(
            "El contenedor se identificó, pero OpenCV no puede decodificar el video. "
            "Prueba a exportarlo en H.264 dentro de MP4."
        )
    ok, frame = capture.read()
    capture.release()
    if not ok or frame is None:
        raise VideoError(
            "No se pudo leer el primer fotograma. El códec no es compatible o el archivo está dañado."
        )


def make_thumbnails(path: Path, dest: Path, duration: float, count: int = 12) -> list[dict]:
    dest.mkdir(parents=True, exist_ok=True)
    count = max(4, min(count, 16))
    interval = max(duration / count, 0.2)
    pattern = dest / "thumb_%02d.jpg"
    result = _run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-vf",
            f"fps=1/{interval:.4f},scale=180:-2",
            "-frames:v",
            str(count),
            str(pattern),
        ]
    )
    if result.returncode != 0:
        return []
    thumbs = []
    for index, file in enumerate(sorted(dest.glob("thumb_*.jpg"))):
        thumbs.append({"t": round(min(duration, index * interval), 3), "file": file.name})
    (dest / "thumbs.json").write_text(json.dumps(thumbs), encoding="utf-8")
    return thumbs


def load_thumbnails(dest: Path) -> list[dict]:
    meta = dest / "thumbs.json"
    if not meta.is_file():
        return []
    return json.loads(meta.read_text(encoding="utf-8"))


def grab_frames(path: Path, times: list[float], progress=None) -> dict[float, np.ndarray]:
    """Un solo recorrido del archivo. Evita saltos imprecisos del códec."""
    if not times:
        return {}
    capture = cv2.VideoCapture(str(path))
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0) or 30.0
    wanted = sorted(set(round(float(t), 3) for t in times if t >= 0))
    found: dict[float, np.ndarray] = {}
    index = 0
    cursor = 0
    total = max(1, len(wanted))
    while cursor < len(wanted):
        ok, frame = capture.read()
        if not ok:
            break
        timestamp = index / fps
        index += 1
        while cursor < len(wanted) and wanted[cursor] <= timestamp + 0.5 / fps:
            found[wanted[cursor]] = frame.copy()
            cursor += 1
            if progress and (cursor == 1 or cursor == total or cursor % 12 == 0):
                progress(cursor / total, f"Leyendo fotogramas ({cursor}/{total})")
    capture.release()
    return found


def save_jpeg(frame: np.ndarray, path: Path, max_width: int = 720) -> None:
    image = frame
    height, width = image.shape[:2]
    if width > max_width:
        scale = max_width / width
        image = cv2.resize(image, (max_width, max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), image, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
