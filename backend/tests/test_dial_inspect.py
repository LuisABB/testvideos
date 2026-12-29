from pathlib import Path

import cv2
import numpy as np

from app.dial_inspect import (
    design_matches_sku,
    dial_design_features,
    inspect_frames_against_skus,
    looks_like_dial,
    sku_profile,
)
from app.product_match import compare_product, findings_from_dial_spans
from app.prompt_mejora import build_improvement_prompt
from app.report import safety_from_risk, safety_label

FIXTURES = Path(__file__).parent / "fixtures" / "dials"


def _load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / name))
    assert image is not None
    return image


def _refs() -> list[tuple]:
    return [
        ("sku_plateado_negro", _load("sku_plateado_negro.jpg"), ""),
        ("sku_azul", _load("sku_azul.jpg"), ""),
    ]


def test_morph_dial_does_not_match_sku_design():
    sku = sku_profile(_load("sku_plateado_negro.jpg"))
    frame = _load("frame_morph_1_7.jpg")
    scan = inspect_frames_against_skus({1.7: frame}, _refs(), None)
    assert scan["mismatches"], "el alzado deformado tiene que marcarse"
    chosen = scan["mismatches"][0]
    assert chosen["reference_id"] == "sku_plateado_negro"
    assert "plateado" in chosen["variant"]
    assert "negra" in chosen["variant"]
    design = chosen["dial"]["design"]
    ok, differences = design_matches_sku(design, sku["design"])
    assert ok is False
    assert differences
    assert int(design["short_ticks"]) <= 22 or float(design["tick_width"]) >= 18


def test_upload_ids_pair_morph_with_single_sku_photo():
    refs = [
        ("up06", _load("sku_grupo.jpg"), "upload://gallery_01.jpg"),
        ("up05", _load("sku_plateado_negro.jpg"), "upload://variant_plateado_negro.jpg"),
    ]
    scan = inspect_frames_against_skus({1.7: _load("frame_morph_1_7.jpg")}, refs, None)
    assert scan["mismatches"]
    assert scan["mismatches"][0]["reference_id"] == "up05"
    assert "plateado" in scan["mismatches"][0]["variant"]


def test_clean_closeups_match_sku_design():
    refs = _refs()
    for stamp, name in ((2.5, "frame_clean_2_5.jpg"), (3.9, "frame_clean_3_9.jpg")):
        scan = inspect_frames_against_skus({stamp: _load(name)}, refs, None)
        assert scan["observations"], name
        assert scan["mismatches"] == [], name
        dial = scan["observations"][0]["dial"]
        assert looks_like_dial(dial["crop"], dial["design"])
        ok, _differences = design_matches_sku(dial["design"], None)
        assert ok is True


def test_clean_dial_crop_keeps_fine_indices():
    sku = sku_profile(_load("sku_plateado_negro.jpg"))
    scan = inspect_frames_against_skus({2.5: _load("frame_clean_2_5.jpg")}, _refs(), None)
    assert scan["observations"]
    inspected = scan["observations"][0]["dial"]
    features = dial_design_features(inspected["crop"])
    ok, differences = design_matches_sku(features, sku["design"])
    assert ok is True
    assert differences == []
    assert features["short_ticks"] >= 34


def test_local_dial_mismatch_without_api_key_raises_product_risk(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    product = compare_product(
        [("sku_plateado_negro", FIXTURES / "sku_plateado_negro.jpg", "")],
        {1.7: _load("frame_morph_1_7.jpg")},
        tmp_path / "evidence",
        "dial1",
        2.0,
        "",
        vision_fn=lambda *_args, **_kwargs: {
            "status": "unavailable",
            "detail": "Falta OPENAI_API_KEY en el servidor.",
            "payload": None,
        },
    )
    assert product["status"] == "ok"
    assert product["risk_score"] == 62
    assert product["findings"]
    finding = product["findings"][0]
    assert finding["type"] == "product_mismatch"
    assert "La esfera del" in finding["reason"]
    assert "difiere de la foto del SKU" in finding["reason"]
    assert "1.7" in finding["reason"]
    assert finding["evidence"]
    assert any("dial_pair_" in item["url"] for item in finding["evidence"])
    pair = next(item for item in product["comparison"]["pairs"] if abs(item["t"] - 1.7) < 0.06)
    assert pair["reference_id"] == "sku_plateado_negro"
    assert pair.get("mismatch") is True
    assert safety_from_risk(product["risk_score"]) < 80
    assert safety_label(product["risk_score"]) in {"Revisar", "Riesgo alto"}
    get_settings.cache_clear()


def test_clean_frame_without_api_key_does_not_flag_dial(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    product = compare_product(
        [("sku_plateado_negro", FIXTURES / "sku_plateado_negro.jpg", "")],
        {2.5: _load("frame_clean_2_5.jpg")},
        tmp_path / "evidence",
        "dial2",
        3.0,
        "",
    )
    assert product["status"] == "unavailable"
    assert product["risk_score"] is None
    assert product["findings"] == []
    get_settings.cache_clear()


def test_dial_finding_prompt_says_how_to_fix_the_stretch():
    spans = [
        {
            "start_s": 1.6,
            "end_s": 1.8,
            "items": [
                {
                    "t": 1.7,
                    "variant": "reloj plateado con esfera negra",
                    "reference_id": "sku_plateado_negro",
                    "comparison": {
                        "differences": [
                            "los índices son barras gruesas y no las marcas finas de la ficha",
                            "faltan los números 12/3/6/9",
                        ]
                    },
                    "dial": {"crop": None},
                }
            ],
        }
    ]
    findings = findings_from_dial_spans(spans, 15.1)
    assert findings
    reason = findings[0]["reason"]
    assert reason.startswith("La esfera del reloj plateado con esfera negra")
    assert "1.6" in reason and "1.8" in reason
    report = {
        "global_risk_score": 62,
        "safety_score": 38,
        "metadata": {"duration_s": 15.1},
        "findings": findings,
        "policies": [],
        "modules": {},
    }
    prompt = build_improvement_prompt(report)
    lowered = prompt.lower()
    assert "esfera" in lowered
    assert "sku" in lowered or "ficha" in lowered
    assert "1.6" in prompt or "1,6" in prompt or "0:01.6" in prompt
    assert "9:16" not in prompt
    assert "vertical" not in lowered
