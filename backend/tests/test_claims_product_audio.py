from pathlib import Path

import cv2
import numpy as np

from app.claims import find_claims
from app.media import probe
from app.motion import VideoError
from app.ocr import ocr_status, read_frame
from app.product import compare_references, histogram_similarity
from app.report import DISCLAIMER
from tests.test_motion import _write_mp4, blank, draw_watch


def test_claims_are_not_marked_false():
    result = find_claims(
        [
            {
                "t": 1.2,
                "text": "Reloj resistente al agua 50M con garantía de por vida y 30% de descuento",
                "source": "ocr",
            }
        ]
    )
    groups = {item["group"] for item in result["claims"]}
    assert {"agua", "garantia", "absoluto", "precio"} <= groups
    blob = str(result).lower()
    assert "falso" not in blob or "no se clasifica como falso" in blob
    assert result["category"] == "revisar"
    assert "20 puntos" in result["score_formula"]


def test_ai_label_text_is_not_compliance():
    result = find_claims([{"t": 0.4, "text": "Video generado por IA", "source": "ocr"}])
    assert result["ai_label_texts"]
    assert result["ai_label_texts"][0]["text"].startswith("Video")


def test_reference_similarity_does_not_claim_authenticity():
    same = draw_watch(blank(w=200, h=280), (40, 160, 200))
    other = draw_watch(blank(w=200, h=280, color=(180, 40, 40)), (20, 20, 180))
    close = histogram_similarity(same, same.copy())
    far = histogram_similarity(same, other)
    assert close > 0.9
    assert far < close
    report = compare_references([("ref", same)], [(0.5, other)])
    assert report["best_similarity"] < 0.85
    assert "auténtico" not in report["detail"].lower()
    assert "no demuestra" in report["detail"]


def test_video_without_audio_track(tmp_path: Path):
    frame = draw_watch(blank(w=320, h=480), (40, 160, 200))
    path = tmp_path / "mudo.mp4"
    _write_mp4(path, [frame] * 20, fps=25)
    meta = probe(path)
    assert meta["has_audio"] is False
    assert meta["width"] == 320
    assert meta["aspect"]


def test_corrupt_probe(tmp_path: Path):
    path = tmp_path / "roto.mp4"
    path.write_bytes(b"no-video")
    with __import__("pytest").raises(VideoError):
        probe(path)


def test_ocr_reads_a_real_frame():
    status = ocr_status()
    assert status["available"], status
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (960, 240), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 52)
    draw.text((40, 80), "Resistente al agua 50M", fill="black", font=font)
    frame = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    fragments = read_frame(frame, 1.5)
    text = " ".join(item["text"] for item in fragments).lower()
    assert "agua" in text
    assert fragments[0]["t"] == 1.5
    assert "ocr_confidence" in fragments[0]


def test_disclaimer_never_approves():
    lowered = DISCLAIMER.lower()
    assert "aprobado" not in lowered
    assert "libre de infracciones" not in lowered
    assert "tiktok" in lowered
