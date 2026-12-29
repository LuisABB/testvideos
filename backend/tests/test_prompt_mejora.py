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
    assert prompt.lstrip().startswith("Variantes:")
    assert "Escena:" in prompt
    assert "Secuencia de tomas:" in prompt
    assert "Requisitos:" in prompt
    assert "Estilo:" in prompt
    assert "Qué conservar" not in prompt
    assert "consérvalo" not in prompt
    assert "Conserva la duración original" not in prompt
    assert "corta o rehaz" not in prompt
    assert not contains_edit_language(prompt)
    assert "9:16" not in prompt
    assert "@" not in prompt
    assert len(prompt) <= 4000
    assert "contenido generado por IA" in prompt
    assert "Sin tarjeta" in prompt or "pantalla final" in prompt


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
    assert "15.0 segundos" in prompt
    assert "0:00.0" in prompt
    assert "mano" in prompt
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
    assert "Sin códigos QR" in text
    assert "resistencia al agua" in text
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
    assert "En el video, de 0:01.6 a 0:01.8:" in prompt
    assert "En la ficha:" in prompt
    assert "En la ficha se ve: los índices son barras gruesas" not in prompt
    variants = prompt.split("Escena:")[0]
    assert "faltan los números" not in variants
    assert "logotipo está deformado" not in variants
    assert "números 12/3/6/9 en su sitio" in variants
    assert "Evitar:" in prompt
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
    assert "La mano gira el reloj." in repaired


def test_high_safety_without_findings_still_describes_the_full_video():
    report = _report([], global_risk_score=0, safety_score=100)
    text = build_improvement_prompt(report)
    _assert_generation_prompt(text)
    assert "puede quedarse como está" not in text
