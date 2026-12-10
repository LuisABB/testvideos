"""Genera un video de prueba y el informe real de ese archivo.

No es un video de Seedance ni un caso de la cuenta. Sirve para ver el formato
con mediciones hechas por el programa.
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.pipeline import run_analysis  # noqa: E402
from app.report import to_markdown  # noqa: E402
from tests.test_motion import _write_mp4, blank, draw_watch  # noqa: E402


def frame_with_text(base: np.ndarray, text: str) -> np.ndarray:
    image = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
    draw.text((24, 36), text, fill=(20, 20, 20), font=font)
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def main() -> None:
    out_dir = ROOT / "ejemplos"
    out_dir.mkdir(exist_ok=True)
    video_path = out_dir / "video_de_prueba_presentacion.mp4"
    width, height, fps = 360, 640, 25
    colors = [(170, 80, 40), (40, 80, 170), (50, 140, 70), (40, 40, 40)]
    frames: list[np.ndarray] = []
    stills = []
    for index, color in enumerate(colors):
        still = draw_watch(blank(w=width, h=height, color=color), (235, 220, 180))
        if index == 1:
            still = frame_with_text(still, "Garantia de por vida")
        stills.append(still)
    for index, still in enumerate(stills):
        frames.extend([still] * (fps * 2))
        if index < len(stills) - 1:
            nxt = stills[index + 1]
            for step in range(1, 6):
                frames.append(cv2.addWeighted(still, 1 - step / 5, nxt, step / 5, 0))
    card = blank(w=width, h=height, color=(12, 12, 12))
    cv2.rectangle(card, (90, 250), (270, 390), (230, 230, 230), -1)
    card = frame_with_text(card, "LOGO")
    frames.extend([card] * (fps * 3))
    _write_mp4(video_path, frames, fps=fps)

    evidence = out_dir / "evidencia_prueba"
    if evidence.exists():
        import shutil

        shutil.rmtree(evidence)
    video = {
        "id": "ejemplo",
        "filename": video_path.name,
        "duration_s": len(frames) / fps,
        "width": width,
        "height": height,
        "fps": fps,
        "aspect": "9:16",
        "has_audio": 0,
        "video_codec": "h264",
        "audio_codec": "",
        "size_bytes": video_path.stat().st_size,
        "parent_id": None,
    }

    def progress(fraction: float, stage: str) -> None:
        print(f"{fraction:.0%} {stage}")

    from app.config import default_thresholds

    report = run_analysis(
        video,
        "ejemplo",
        video_path,
        [],
        evidence,
        default_thresholds(),
        progress,
    )
    header = """# Informe de ejemplo

Este informe se generó el 22 de octubre de 2026 ejecutando Marco sobre
`ejemplos/video_de_prueba_presentacion.mp4`.

Ese archivo es un video vertical renderizado en este equipo: cuatro fotos de un
reloj dibujado, fundidos cortos y una pantalla final con un rectángulo. No es
un export de Seedance 2.0 Fast ni un video de la cuenta. Las cifras de abajo
salen de esa medición, no de un texto de muestra.

"""
    markdown = header + to_markdown(report)
    destination = out_dir / "informe_video_de_prueba.md"
    destination.write_text(markdown, encoding="utf-8")
    print(destination)
    print(report["category"], report["global_risk_score"])


if __name__ == "__main__":
    main()
