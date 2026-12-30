import json
from pathlib import Path

from app.prompt_mejora import (
    attach_prompt,
    build_improvement_prompt,
    contains_edit_language,
    format_time,
    repair_generation_prompt,
    split_mismatch,
    variants_block_first,
)


def _policy(policy_id: str, title: str, evidence: list[str]) -> dict:
    return {
        "id": policy_id,
        "title": title,
        "market": "MX",
        "related_evidence": evidence,
        "summary": title,
    }


def _finding(**overrides) -> dict:
    base = {
        "id": "f1",
        "module": "visual",
        "type": "still_frame",
        "severity": "alto",
        "cuenta_en_riesgo": True,
        "start_s": 0.0,
        "end_s": 15.067,
        "title": "Fotograma fijo",
        "reason": "No se mueve.",
        "recommendation": "Graba la mano.",
    }
    base.update(overrides)
    return base


def _report(findings: list[dict], **overrides) -> dict:
    report = {
        "global_risk_score": 100.0,
        "safety_score": 0.0,
        "metadata": {"duration_s": 15.033},
        "findings": findings,
        "policies": [],
        "modules": {"audio": {"ocr_fragments": [], "transcript": {"text": "", "segments": []}}},
    }
    report.update(overrides)
    return report


def _labeled(folder: str, filename: str) -> dict:
    path = Path(__file__).resolve().parents[2] / "evaluacion" / folder / "raw_reports.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return next(item["report"] for item in payload["results"] if item["id"] == filename)


def _assert_generation_prompt(prompt: str) -> None:
    assert variants_block_first(prompt)
    assert prompt.lstrip().startswith("Variants:")
    assert "Scene:" in prompt
    assert "Shot sequence:" in prompt
    assert "Requirements:" in prompt
    assert "Style:" in prompt
    assert "Qué conservar" not in prompt
    assert "consérvalo" not in prompt
    assert "Conserva la duración original" not in prompt
    assert "corta o rehaz" not in prompt
    assert not contains_edit_language(prompt)
    assert "9:16" not in prompt
    assert "@" not in prompt
    assert len(prompt) <= 4000
    assert "AI content" in prompt or "AI-generated" in prompt
    assert "static end card" in prompt
    assert "color of that variant" not in prompt
    assert "del color de esa variante" not in prompt
    assert "http" not in prompt.lower()
    assert "~tplv" not in prompt
    assert ".webp" not in prompt
    shots = prompt.split("Shot sequence:")[1].split("Requirements:")[0]
    for line in shots.splitlines():
        if line.strip().startswith("From "):
            assert "Variant " in line or "listing watch" in line


def test_times_match_the_report_clock():
    assert format_time(12.521) == "0:12.5"
    assert format_time(14.399) == "0:14.4"
    assert format_time(0) == "0:00.0"


def test_false_case_is_a_full_generation_prompt():
    report = _labeled("despues_false", "7688988842359049492")
    score = report["global_risk_score"]
    prompt = build_improvement_prompt(report)
    assert score == report["global_risk_score"] == 100.0
    _assert_generation_prompt(prompt)
    assert "CURREN" in prompt
    assert "15.0 seconds" in prompt
    assert "0:00.0" in prompt
    assert "hand" in prompt.lower()
    assert "MAD" not in prompt
    assert "50m" not in prompt
    assert "Reino Unido" not in prompt


def test_true_case_still_writes_the_whole_video():
    report = _labeled("despues_true", "87a92295413dc441eff85a33f4ef617f")
    prompt = build_improvement_prompt(report)
    assert report["global_risk_score"] == 16.01
    _assert_generation_prompt(prompt)
    assert "CURREN" in prompt
    assert "puede quedarse como está" not in prompt


def test_claim_and_qr_stay_out_of_invented_specs():
    report = _report(
        [
            _finding(
                id="qr",
                type="qr_code",
                severity="alto",
                start_s=3.2,
                end_s=3.2,
                title="QR",
                recommendation="Quita el código QR.",
            ),
            _finding(
                id="agua",
                module="commercial",
                type="claim_agua",
                severity="revisar",
                start_s=4.0,
                end_s=5.2,
                title="Agua",
                reason="Aparece «50m».",
                recommendation="Contrasta la frase.",
            ),
        ],
        policies=[
            _policy("mx-fuera-de-plataforma", "Contacto y QR fuera de TikTok Shop", ["3.2 s QR"]),
            _policy("mx-afirmaciones", "Precio, absolutos y atributos que no coinciden", ["50m"]),
            _policy("uk-agua", "Reino Unido", ["50m"]) | {"market": "UK"},
        ],
        global_risk_score=70,
        safety_score=30,
    )
    before = report["global_risk_score"]
    updated = attach_prompt(report)
    assert updated["global_risk_score"] == before
    assert report.get("prompt_mejora") is None
    text = updated["prompt_mejora"]
    _assert_generation_prompt(text)
    assert "50m" not in text
    assert "QR" in text
    assert "water-resistance" in text
    again = attach_prompt(updated)
    assert again is updated


def test_mismatch_splits_video_defects_from_listing_design():
    finding = {
        "id": "product-mismatch-1",
        "module": "product",
        "type": "product_mismatch",
        "severity": "alto",
        "cuenta_en_riesgo": True,
        "start_s": 1.6,
        "end_s": 1.8,
        "title": "La esfera del video no coincide con la ficha",
        "reason": (
            "La esfera del reloj plateado con esfera negra en el video difiere de la foto del SKU: "
            "los índices son barras gruesas y no las marcas finas de la ficha, faltan los números 12/3/6/9, "
            "el logotipo está deformado."
        ),
        "recommendation": "Copia la ficha.",
        "metrics": {
            "differences": [
                "los índices son barras gruesas y no las marcas finas de la ficha",
                "faltan los números 12/3/6/9",
                "el logotipo está deformado",
            ]
        },
    }
    video, listing = split_mismatch(finding)
    assert "faltan los números 12/3/6/9" in video
    assert "logotipo está deformado" in video
    assert "números 12/3/6/9 en su sitio" in listing
    assert "faltan" not in listing
    prompt = build_improvement_prompt(_report([finding], metadata={"duration_s": 15.0}))
    _assert_generation_prompt(prompt)
    assert "In the video from 0:01.6 to 0:01.8" in prompt
    assert "On the listing:" in prompt
    assert "En la ficha se ve: los índices son barras gruesas" not in prompt
    variants = prompt.split("Scene:")[0]
    assert "faltan los números" not in variants
    assert "logotipo está deformado" not in variants
    assert "12/3/6/9" in variants
    assert "Avoid:" in prompt
    assert "subesferas" not in prompt
    assert "ventana de fecha" not in prompt


def test_repair_puts_variants_first_and_drops_edit_language():
    report = _report([])
    broken = (
        "Escena: un reloj.\n"
        "De 0:00.0 a 0:10.0: consérvalo.\n"
        "Corta o rehaz este tramo.\n"
        "La mano gira el reloj."
    )
    repaired = repair_generation_prompt(broken, report)
    assert variants_block_first(repaired)
    assert "consérvalo" not in repaired
    assert "Corta o rehaz" not in repaired
    assert repaired.lstrip().startswith("Variants:")


def test_high_safety_without_findings_still_describes_the_full_video():
    report = _report([], global_risk_score=0, safety_score=100)
    text = build_improvement_prompt(report)
    _assert_generation_prompt(text)
    assert "puede quedarse como está" not in text


def _five_variant_report() -> dict:
    labels = ["azul", "dorado", "negro", "plateado", "plateado negro"]
    refs = [
        {"id": f"ref{index:02d}", "label": label, "url": f"/ref{index}.jpg", "source_url": f"https://cdn.example/{label.replace(' ', '')}.jpg"}
        for index, label in enumerate(labels, start=1)
    ]
    timeline = [{"t": 0.4 + index, "variant": label, "label": label} for index, label in enumerate(labels)]
    descriptions = {
        "azul": {
            "case_color": "rose-gold",
            "bracelet_color": "blue",
            "dial_color": "blue",
            "indices": "rose-gold thin stick indices",
            "hands": "rose-gold hands",
            "logo_text": "CURREN",
            "logo_position": "below 12",
            "logo_orientation": "horizontal",
            "numerals": "12/3/6/9",
        },
        "dorado": {
            "case_color": "gold",
            "bracelet_color": "gold",
            "dial_color": "white",
            "indices": "gold thin stick indices",
            "hands": "gold hands",
            "logo_text": "CURREN",
            "logo_position": "below 12",
            "logo_orientation": "horizontal",
            "numerals": "12/3/6/9",
        },
        "negro": {
            "case_color": "black",
            "bracelet_color": "black",
            "dial_color": "black",
            "indices": "rose-gold thin stick indices",
            "hands": "rose-gold hands",
            "logo_text": "CURREN",
            "logo_position": "below 12",
            "logo_orientation": "horizontal",
            "numerals": "12/3/6/9",
        },
        "plateado": {
            "case_color": "silver",
            "bracelet_color": "silver",
            "dial_color": "white",
            "indices": "silver thin stick indices",
            "hands": "silver hands",
            "logo_text": "CURREN",
            "logo_position": "below 12",
            "logo_orientation": "horizontal",
            "numerals": "12/3/6/9",
        },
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
        },
    }
    findings = [
        {
            "id": "product-mismatch-1",
            "module": "product",
            "type": "product_mismatch",
            "severity": "alto",
            "start_s": 1.9,
            "end_s": 1.9,
            "title": "La esfera del video no coincide con la ficha",
            "reason": "La esfera del reloj plateado con esfera negra en el video difiere de la foto del SKU: faltan los números 12/3/6/9.",
            "metrics": {"differences": ["faltan los números 12/3/6/9"], "variant": "plateado negro"},
        },
        {
            "id": "product-mismatch-2",
            "module": "product",
            "type": "product_mismatch",
            "severity": "alto",
            "start_s": 1.9,
            "end_s": 2.0,
            "title": "La esfera del video no coincide con la ficha",
            "reason": "La esfera del reloj plateado con esfera negra sigue distinta.",
            "metrics": {"differences": ["el logotipo está deformado"], "variant": "plateado negro"},
        },
    ]
    return _report(
        findings,
        metadata={"duration_s": 15.0},
        filename="curren-8321.mp4",
        prompt_entrada=(
            "Cinco relojes CURREN 8321 en grupo: azul, dorado, negro, plateado y plateado negro. "
            "Luego una mano alza el plateado con esfera negra."
        ),
        modules={
            "audio": {"ocr_fragments": [{"text": "CURREN"}], "transcript": {"text": "", "segments": []}},
            "product": {
                "comparison": {
                    "product_url": "https://www.relojescurrenmexico.com.mx/producto/curren-8321-dorado/",
                    "references": refs,
                    "pairs": [],
                    "variant_timeline": timeline,
                    "variant_descriptions": descriptions,
                    "judges": {
                        "primary": {
                            "mismatches": [
                                {
                                    "variant": "plateado con esfera negra",
                                    "differences": ["faltan los números 12/3/6/9", "índices gruesos"],
                                    "reason_es": "Faltan los números 12/3/6/9 y el logotipo CURREN.",
                                    "logo_letters": "CURREN",
                                }
                            ]
                        }
                    },
                }
            },
        },
    )


def test_five_variants_are_listed_with_concrete_english_design():
    prompt = build_improvement_prompt(_five_variant_report())
    _assert_generation_prompt(prompt)
    variants = prompt.split("Scene:")[0]
    for name in ("Blue", "Gold", "Black", "Silver", "Silver with black dial"):
        assert name in variants
    assert variants.count("Silver with black dial") >= 1
    assert "silver case, silver bracelet, black dial" in variants
    assert "rose-gold case, blue bracelet, blue dial" in variants
    assert "gold case, gold bracelet, white dial" in variants
    assert "black case, black bracelet, black dial" in variants
    assert "blue case" not in variants
    assert "gold-tone dial" not in variants
    assert "light dial" not in variants
    assert variants.count("numerals 12/3/6/9") == 5
    assert variants.count("CURREN logo horizontal below 12") == 5
    assert "CURREN" in variants
    assert "12/3/6/9" in variants
    assert "caja y correa del color de esa variante" not in prompt
    assert "color of that variant" not in prompt
    assert "logotipo legible y alineado" not in prompt
    # La frase genérica no se repite por variante.
    assert prompt.count("Copy the listing photo") == 0
    shot = prompt.split("Shot sequence:")[1].split("Requirements:")[0]
    assert "group shot" in shot.lower()
    assert "Variant 1 (Blue)" in shot
    assert "Variant 2 (Gold)" in shot
    assert "Variant 5 (Silver with black dial)" in shot
    assert "at 0:01.9" in prompt
    assert "from 0:01.9 to 0:01.9" not in prompt
    assert "de 0:01.9 a 0:01.9" not in prompt


def test_legacy_variantes_header_is_accepted_when_reading_history():
    assert variants_block_first("Variantes:\n1) plata", allow_legacy=True)
    assert not variants_block_first("Variantes:\n1) plata")
    assert variants_block_first("Variants:\n1) Silver")
