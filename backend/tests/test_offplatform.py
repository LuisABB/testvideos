"""QR, contacto fuera de la tienda y marca de agua. Clips sintéticos."""

from __future__ import annotations

import cv2
import numpy as np

from app.offplatform import find_contact, scan_qr, scan_watermarks


def test_contact_patterns_match_mexico_examples():
    hits = find_contact(
        [
            {"t": 1.0, "text": "Escribe al +52 55 1234 5678 o al WhatsApp", "source": "ocr"},
            {"t": 2.0, "text": "Sígueme @relojesgoyo y el link en bio", "source": "ocr"},
            {"t": 3.0, "text": "Más modelos en www.tienda.mx", "source": "ocr"},
        ]
    )
    kinds = {kind for hit in hits for kind in hit["kinds"]}
    assert {"telefono", "usuario", "link_en_bio", "dominio"} <= kinds


def test_plain_product_text_is_not_contact():
    hits = find_contact([{"t": 0.0, "text": "CURREN acero inoxidable", "source": "ocr"}])
    assert hits == []


def test_qr_detector_reads_a_real_code_and_ignores_a_watch_dial():
    encoder = cv2.QRCodeEncoder.create()
    code = encoder.encode("https://tienda.example/reloj")
    canvas = np.full((480, 360, 3), 255, np.uint8)
    code_bgr = cv2.cvtColor(code, cv2.COLOR_GRAY2BGR)
    resized = cv2.resize(code_bgr, (180, 180), interpolation=cv2.INTER_NEAREST)
    canvas[40:220, 40:220] = resized
    hits = scan_qr({1.5: canvas})
    assert hits
    assert "tienda.example" in hits[0]["value"]

    dial = np.full((480, 360, 3), 30, np.uint8)
    cv2.circle(dial, (180, 240), 90, (220, 220, 220), -1)
    cv2.circle(dial, (180, 240), 70, (20, 20, 20), 2)
    for angle in range(0, 360, 30):
        rad = np.deg2rad(angle)
        tip = (int(180 + 60 * np.sin(rad)), int(240 - 60 * np.cos(rad)))
        cv2.line(dial, (180, 240), tip, (20, 20, 20), 2)
    assert scan_qr({0.0: dial}) == []


def test_corner_watermark_reads_tiktok_and_ignores_the_center(tmp_path):
    frame = np.full((640, 360, 3), 255, np.uint8)
    cv2.putText(frame, "CURREN", (120, 320), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2, cv2.LINE_AA)
    hits = scan_watermarks({0.5: frame}, limit=1)
    assert hits == []
    cv2.putText(frame, "TikTok", (8, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2, cv2.LINE_AA)
    hits = scan_watermarks({0.5: frame}, limit=1)
    assert hits
    assert hits[0]["platform"].lower() == "tiktok"
