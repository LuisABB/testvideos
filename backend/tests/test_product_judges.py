from pathlib import Path

import numpy as np

from app.product_judges import (
    CLAUDE_JUDGE_MAX_TOKENS,
    annotate_pair_judges,
    combine_judge_payloads,
    judge_primary_model,
    judge_secondary_model,
    parse_judge_json,
    run_dual_judges,
)
from app.product_match import compare_product


def _payload(stamp: float, reason: str) -> dict:
    return {
        "match": False,
        "severity": "alto",
        "pairings": [{"timestamp_s": stamp, "reference_id": "sku", "variant": "plateado negro"}],
        "mismatches": [
            {
                "timestamp_s": stamp,
                "variant": "plateado negro",
                "differences": ["logotipo CUKREN"],
                "reason_es": reason,
                "logo_letters": "CUKREN",
            }
        ],
        "notes": reason,
    }


def test_judge_defaults(monkeypatch):
    from app.config import get_settings

    monkeypatch.delenv("MARCO_PRODUCT_JUDGE_PRIMARY", raising=False)
    monkeypatch.delenv("MARCO_PRODUCT_JUDGE_SECONDARY", raising=False)
    monkeypatch.delenv("MARCO_PRODUCT_VISION_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_VISION_MODEL", raising=False)
    monkeypatch.delenv("CLAUDE_VISION_MODEL", raising=False)
    monkeypatch.delenv("MARCO_PROMPT_MODEL", raising=False)
    get_settings.cache_clear()
    settings = get_settings()
    assert judge_primary_model() == "claude-opus-5-6"
    assert judge_secondary_model() == "gpt-5.4"
    assert settings.openai_vision_model == "gpt-5.4"
    assert settings.claude_vision_model == "claude-opus-5-6"
    assert settings.prompt_model == "gpt-5.4"
    assert CLAUDE_JUDGE_MAX_TOKENS == 8000

    monkeypatch.setenv("MARCO_PRODUCT_JUDGE_PRIMARY", "otro-claude")
    monkeypatch.setenv("OPENAI_VISION_MODEL", "otro-gpt")
    get_settings.cache_clear()
    assert judge_primary_model() == "otro-claude"
    assert get_settings().openai_vision_model == "otro-gpt"
    get_settings.cache_clear()


def test_or_combination_flags_if_either_judge_flags():
    primary = {
        "status": "ok",
        "model": "claude-opus-5-6",
        "payload": _payload(1.7, "El logotipo se lee CUKREN."),
    }
    secondary = {
        "status": "ok",
        "model": "gpt-5.4",
        "payload": {"match": True, "severity": "none", "mismatches": [], "pairings": [], "notes": "Se ve limpio."},
    }
    combined = combine_judge_payloads(primary, secondary)
    assert combined is not None
    assert combined["match"] is False
    assert combined["mismatches"][0]["timestamp_s"] == 1.7
    assert combined["mismatches"][0]["judge"] == "primary"

    pairs = annotate_pair_judges(
        [{"t": 1.7, "frame_url": "f", "reference_url": "r"}],
        [],
        {
            "primary": {"status": "ok", "model": "claude-opus-5-6", "mismatches": primary["payload"]["mismatches"]},
            "secondary": {"status": "ok", "model": "gpt-5.4", "mismatches": []},
        },
    )
    assert pairs[0]["mismatch"] is True
    assert pairs[0]["judges_agreed"] is False
    flagged = {row["id"]: row["flagged"] for row in pairs[0]["judges"]}
    assert flagged["primary"] is True
    assert flagged["secondary"] is False
    assert flagged["deterministic"] is False

    spanned = annotate_pair_judges(
        [{"t": 1.8, "frame_url": "f2", "reference_url": "r", "mismatch": True}],
        [{"start_s": 1.6, "end_s": 1.8, "reason": "La esfera cambia entre 1.6 s y 1.8 s."}],
        {},
    )
    local = next(row for row in spanned[0]["judges"] if row["id"] == "deterministic")
    assert local["flagged"] is True
    assert "1.6" in local["reason"]


def test_missing_provider_continues_with_the_other():
    def primary(_items):
        return {
            "status": "unavailable",
            "provider": "claude",
            "model": "claude-opus-5-6",
            "detail": "Falta ANTHROPIC_API_KEY. El juez principal (claude-opus-5-6) no se ejecutó.",
            "payload": None,
        }

    def secondary(_items):
        return {
            "status": "ok",
            "provider": "openai",
            "model": "gpt-5.4",
            "detail": "Segundo juez gpt-5.4.",
            "payload": _payload(1.8, "Los números están deformados."),
        }

    frame = np.zeros((40, 40, 3), dtype=np.uint8)
    result = run_dual_judges(
        [("sku", frame, "")],
        [(1.8, frame)],
        primary_fn=primary,
        secondary_fn=secondary,
    )
    assert result["status"] == "ok"
    assert result["payload"]["mismatches"]
    assert "ANTHROPIC_API_KEY" in result["detail"]
    assert result["judges"]["primary"]["status"] == "unavailable"
    assert result["judges"]["secondary"]["status"] == "ok"


def test_truncated_claude_json_is_repaired():
    truncated = (
        '{"match": false, "severity": "alto", "mismatches": ['
        '{"timestamp_s": 1.7, "variant": "plateado negro", '
        '"differences": ["logotipo CUKREN"], '
        '"reason_es": "A 1.7 s el logotipo se lee CUKREN"'
    )
    payload = parse_judge_json(truncated)
    assert payload["match"] is False
    assert payload["mismatches"][0]["timestamp_s"] == 1.7
    assert "CUKREN" in payload["mismatches"][0]["reason_es"]


def test_dual_judge_or_with_local_dial_check(tmp_path: Path):
    fixtures = Path(__file__).resolve().parent / "fixtures" / "dials"
    frame = __import__("cv2").imread(str(fixtures / "frame_clean_2_5.jpg"))
    assert frame is not None

    def fake_vision(_refs, _frames):
        return {
            "status": "ok",
            "detail": "doble juez simulado",
            "payload": _payload(2.5, "El juez principal leyó CUKREN en un cuadro limpio de control."),
            "judges": {
                "primary": {
                    "status": "ok",
                    "model": "claude-opus-5-6",
                    "mismatches": _payload(2.5, "El juez principal leyó CUKREN.")["mismatches"],
                },
                "secondary": {"status": "ok", "model": "gpt-5.4", "mismatches": []},
            },
        }

    product = compare_product(
        [("sku_plateado_negro", fixtures / "sku_plateado_negro.jpg", "")],
        {2.5: frame},
        tmp_path / "evidence",
        "jueces1",
        3.0,
        "",
        vision_fn=fake_vision,
    )
    assert product["status"] == "ok"
    assert product["risk_score"] == 62
    pair = next(item for item in product["comparison"]["pairs"] if abs(item["t"] - 2.5) < 0.2)
    assert pair["mismatch"] is True
    assert pair["judges_agreed"] is False
    primary = next(item for item in pair["judges"] if item["id"] == "primary")
    assert primary["flagged"] is True
    assert "CUKREN" in primary["reason"]
