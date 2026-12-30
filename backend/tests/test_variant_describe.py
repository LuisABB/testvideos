from pathlib import Path

import cv2
import numpy as np

from app.prompt_mejora import (
    build_improvement_prompt,
    contains_asset_reference,
    repair_generation_prompt,
    shots_use_variant_variables,
)
from app.variant_describe import (
    describe_labeled_variants,
    describe_variant_from_pixels,
    is_listing_variant_label,
)

CASE = Path("/cursor/stores/bot/marco_tiktok_case")


def _watch(dial, case, bracelet, size=240) -> np.ndarray:
    image = np.full((size, size, 3), 255, dtype=np.uint8)
    cx = cy = size // 2
    cv2.rectangle(image, (cx - 28, 8), (cx + 28, cy - 70), bracelet, -1)
    cv2.rectangle(image, (cx - 28, cy + 70), (cx + 28, size - 8), bracelet, -1)
    cv2.circle(image, (cx, cy), 78, case, -1)
    cv2.circle(image, (cx, cy), 62, dial, -1)
    return image


def test_pixel_fallback_reads_case_bracelet_and_dial():
    blue = describe_variant_from_pixels(_watch((180, 40, 20), (40, 90, 180), (180, 40, 20)))
    assert blue["dial_color"] == "blue"
    assert blue["bracelet_color"] == "blue"
    gold = describe_variant_from_pixels(_watch((245, 245, 245), (40, 170, 210), (40, 170, 210)))
    assert gold["dial_color"] == "white"
    assert gold["case_color"] == "gold"
    black = describe_variant_from_pixels(_watch((20, 20, 20), (25, 25, 25), (25, 25, 25)))
    assert black["dial_color"] == "black"
    assert black["case_color"] == "black"


def test_gallery_urls_and_hashes_are_not_variant_labels():
    assert not is_listing_variant_label("https://p16-oec-sg.ibyteimg.com/foo.webp")
    assert not is_listing_variant_label("3a23e0c003ef4d21baf624fa1650593f~tplv-aphluv4xwc-resize-webp:800:800")
    assert not is_listing_variant_label("Foto de referencia")
    assert is_listing_variant_label("plateado negro")
    assert is_listing_variant_label("azul")


def test_nine_gallery_plus_five_variants_lists_only_real_variants():
    refs = []
    for index in range(1, 10):
        refs.append(
            {
                "id": f"gal{index:02d}",
                "label": "Foto de referencia",
                "source_url": (
                    "https://p16-oec-sg.ibyteimg.com/"
                    f"3a23e0c003ef4d21baf624fa1650593{index}~tplv-aphluv4xwc-resize-webp:800:800.webp"
                ),
            }
        )
    labels = ["azul", "dorado", "negro", "plateado", "plateado negro"]
    descriptions = {}
    for index, label in enumerate(labels, start=1):
        refs.append({"id": f"var{index:02d}", "label": label, "source_url": f"upload://variant_{label.replace(' ', '_')}.jpg"})
        descriptions[label] = {
            "case_color": "silver",
            "bracelet_color": "silver",
            "dial_color": "black" if "negro" in label else "white",
            "indices": "thin stick indices",
            "hands": "hands visible",
            "logo_text": "CURREN",
            "logo_position": "below 12",
            "logo_orientation": "horizontal",
            "numerals": "12/3/6/9",
        }
    report = {
        "metadata": {"duration_s": 15.0},
        "findings": [],
        "modules": {
            "audio": {"ocr_fragments": [{"text": "CURREN"}], "transcript": {"text": "", "segments": []}},
            "product": {"comparison": {"references": refs, "pairs": [], "variant_descriptions": descriptions}},
        },
    }
    prompt = build_improvement_prompt(report)
    variants = prompt.split("Scene:")[0]
    entries = [line for line in variants.splitlines() if line[:1].isdigit()]
    assert len(entries) == 5
    assert "Blue (azul)" in variants
    assert "Gold (dorado)" in variants
    assert "Black (negro)" in variants
    assert "Silver (plateado)" in variants
    assert "Silver with black dial (plateado negro)" in variants
    assert not contains_asset_reference(prompt)
    assert "http" not in prompt.lower()
    assert "~tplv" not in prompt
    assert ".webp" not in prompt
    assert shots_use_variant_variables(prompt)
    assert "Variant 1 (Blue)" in prompt


def test_validator_rejects_urls_and_repairs_from_the_report():
    dirty = (
        "Variants:\n"
        "1) https://p16-oec-sg.ibyteimg.com/x.webp: silver case\n\n"
        "Scene:\nA watch.\n\n"
        "Shot sequence:\nFrom 0:00.0 to 0:08.0: close-up of the silver watch.\n\n"
        "Requirements:\n- hand\n\nStyle:\nlight\n"
    )
    assert contains_asset_reference(dirty)
    assert not shots_use_variant_variables(dirty)
    report = {
        "metadata": {"duration_s": 8},
        "findings": [],
        "modules": {
            "product": {
                "comparison": {
                    "references": [{"id": "v1", "label": "plateado negro", "source_url": "upload://x.jpg"}],
                    "variant_descriptions": {
                        "plateado negro": {
                            "case_color": "silver",
                            "bracelet_color": "silver",
                            "dial_color": "black",
                            "indices": "silver thin stick indices",
                            "hands": "silver hands",
                            "logo_text": "CURREN",
                            "logo_position": "below 12",
                            "logo_orientation": "horizontal",
                            "numerals": "12/3/6/9",
                        }
                    },
                }
            }
        },
    }
    repaired = repair_generation_prompt(dirty, report)
    assert repaired.lstrip().startswith("Variants:")
    assert not contains_asset_reference(repaired)
    assert shots_use_variant_variables(repaired)
    assert "Variant 1 (Silver with black dial)" in repaired


def test_description_cache_is_reused(tmp_path: Path):
    image = _watch((20, 20, 20), (180, 180, 180), (180, 180, 180))
    calls = {"n": 0}

    def vision(_image):
        calls["n"] += 1
        return {
            "case_color": "silver",
            "bracelet_color": "silver",
            "dial_color": "black",
            "indices": "silver thin stick indices",
            "hands": "silver hands",
            "logo_text": "CURREN",
            "logo_position": "below 12",
            "logo_orientation": "horizontal",
            "numerals": "12/3/6/9",
        }

    cache = tmp_path / "variant_descriptions.json"
    first = describe_labeled_variants([{"label": "plateado negro", "image": image}], cache_path=cache, vision_fn=vision)
    second = describe_labeled_variants([{"label": "plateado negro", "image": image}], cache_path=cache, vision_fn=vision)
    assert calls["n"] == 1
    assert first["plateado negro"]["dial_color"] == "black"
    assert second["plateado negro"]["case_color"] == "silver"
    assert cache.is_file()


def test_real_curren_photos_pixel_colors_if_present():
    if not (CASE / "variant_azul.jpg").is_file():
        return
    expected = {
        "variant_azul.jpg": ("rose-gold", "blue", "blue"),
        "variant_dorado.jpg": ("gold", "gold", "white"),
        "variant_negro.jpg": ("black", "black", "black"),
        "variant_plateado.jpg": ("silver", "silver", "white"),
        "variant_plateado_negro.jpg": ("silver", "silver", "black"),
    }
    for name, (case, bracelet, dial) in expected.items():
        image = cv2.imread(str(CASE / name))
        described = describe_variant_from_pixels(image)
        assert described["case_color"] == case, (name, described)
        assert described["bracelet_color"] == bracelet, (name, described)
        assert described["dial_color"] == dial, (name, described)
