from pathlib import Path

import cv2

from app.lineup_extract import extract_lineup, extract_lineup_pixels
from app.prompt_mejora import build_improvement_prompt, contains_asset_reference

CASE = Path("/cursor/stores/bot/marco_tiktok_case/gallery_01.jpg")


def test_lineup_photo_extracts_five_watches_with_size_fields():
    if not CASE.is_file():
        return
    image = cv2.imread(str(CASE))
    watches = extract_lineup_pixels(
        image,
        ["azul", "dorado", "negro", "plateado", "plateado negro"],
    )
    assert len(watches) == 5
    labels = [item["label"] for item in watches]
    assert labels == ["plateado", "plateado negro", "negro", "azul", "dorado"]
    for watch in watches:
        assert watch["case_color"]
        assert watch["dial_color"]
        assert watch["case_diameter_rel"]
        assert watch["bracelet_width_rel"]
        assert watch["dial_to_case"]
        assert "not visible" in watch["case_thickness"]
        assert "hand not visible" in watch["size_vs_hand"]
    by_label = {item["label"]: item for item in watches}
    assert by_label["azul"]["dial_color"] == "blue"
    assert by_label["azul"]["bracelet_color"] == "blue"
    assert by_label["dorado"]["dial_color"] == "white"
    assert by_label["dorado"]["case_color"] == "gold"
    assert by_label["negro"]["case_color"] == "black"
    assert by_label["plateado"]["dial_color"] == "white"
    assert by_label["plateado negro"]["dial_color"] == "black"
    assert by_label["plateado negro"]["case_color"] == "silver"


def test_lineup_extraction_feeds_variants_with_size(tmp_path: Path):
    if not CASE.is_file():
        return
    watches = extract_lineup(
        CASE,
        sale_labels=["azul", "dorado", "negro", "plateado", "plateado negro"],
        cache_dir=tmp_path,
        vision=False,
    )
    again = extract_lineup(
        CASE,
        sale_labels=["azul", "dorado", "negro", "plateado", "plateado negro"],
        cache_dir=tmp_path,
        vision=False,
    )
    assert (tmp_path / "lineup_extraction.json").is_file()
    assert [item["label"] for item in again] == [item["label"] for item in watches]
    refs = [{"id": item["label"], "label": item["label"], "source_url": "upload://lineup-crop"} for item in watches]
    report = {
        "metadata": {"duration_s": 15.0},
        "findings": [],
        "modules": {
            "audio": {"ocr_fragments": [{"text": "CURREN"}], "transcript": {"text": "", "segments": []}},
            "product": {
                "comparison": {
                    "references": refs,
                    "variant_descriptions": {item["label"]: item for item in watches},
                }
            },
        },
    }
    prompt = build_improvement_prompt(report)
    variants = prompt.split("Scene:")[0]
    assert variants.count("case diameter ") == 5
    assert variants.count("bracelet width") == 5
    assert variants.count("dial-to-case") == 5
    assert "Variant 1 (" in prompt
    assert not contains_asset_reference(prompt)
    assert "http" not in prompt.lower()
    assert len(prompt) <= 4000
    assert prompt.lstrip().startswith("Variants:")
