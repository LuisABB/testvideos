import json
from pathlib import Path

from app.prompt_mejora import attach_prompt, build_improvement_prompt, format_time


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


def test_times_match_the_report_clock():
    assert format_time(12.521) == "0:12.5"
    assert format_time(14.399) == "0:14.4"
    assert format_time(0) == "0:00.0"


def test_false_case_rewrites_the_still_frame_and_names_only_read_text():
    report = _labeled("despues_false", "7688988842359049492")
    score = report["global_risk_score"]
    prompt = build_improvement_prompt(report)
    assert score == report["global_risk_score"] == 100.0
    assert "1. Objetivo" in prompt
    assert "Video de producto para TikTok Shop México" in prompt
    assert "puede quedarse como está" not in prompt
    assert "No hay un tramo sin hallazgos" in prompt
    assert "De 0:00.0 a 0:15.1: regraba el plano" in prompt
    assert "zoom, un paneo o un temblor sobre una foto" in prompt
    assert "Sin zoom ni paneo sobre una foto." in prompt
    assert "Sin pantallas fijas de más de cerca de 1 segundo." in prompt
    assert "Sin diapositivas." not in prompt
    assert "Sin códigos QR" not in prompt
    assert "Sin afirmaciones absolutas" not in prompt
    assert "water resistant" not in prompt
    assert "ATM" not in prompt
    assert "Imágenes estáticas y clips extremadamente cortos" in prompt
    assert "Participación activa de quien vende" in prompt
    assert "Reino Unido" not in prompt
    assert "En pantalla se leyó: CURREN." in prompt
    assert "reloj CURREN" not in prompt
    assert "9:16" not in prompt
    assert "Formato vertical" not in prompt
    assert "15.0 segundos" in prompt
    assert "MAD" not in prompt
    assert "50m" not in prompt
    assert "fotos del reloj" not in prompt.lower()


def test_true_case_can_stay_and_offers_the_end_card_as_optional():
    report = _labeled("despues_true", "87a92295413dc441eff85a33f4ef617f")
    prompt = build_improvement_prompt(report)
    assert report["global_risk_score"] == 16.01
    assert "El video puede quedarse como está." in prompt
    assert "No hay cambios obligatorios." in prompt
    assert "De 0:00.0 a 0:15.0: consérvalo." in prompt
    assert "De 0:12.5 a 0:14.4: si quieres pulirlo, reemplaza la pantalla final fija por un cierre con la mano girando el reloj." in prompt
    assert "En pantalla se leyó: reloj CURREN." in prompt
    assert "No inventes medidas" in prompt
    assert "Sin pantallas fijas" not in prompt
    assert "Imágenes estáticas" not in prompt


def test_claim_and_qr_add_only_their_requirements_and_do_not_invent_specs():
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
    assert "En 0:03.2: quita el código QR." in text
    assert "De 0:04.0 a 0:05.2: quita la frase de resistencia al agua" in text
    assert "50m" not in text
    assert "Sin códigos QR" in text
    assert "Sin afirmaciones absolutas ni de resistencia al agua" in text
    assert "Contacto y QR fuera de TikTok Shop" in text
    assert "Reino Unido" not in text
    again = attach_prompt(updated)
    assert again is updated


def test_product_mismatch_keep_span_does_not_cover_the_finding_second():
    findings = [
        {
            "id": "product-mismatch-1",
            "module": "product",
            "type": "product_mismatch",
            "severity": "alto",
            "cuenta_en_riesgo": True,
            "start_s": 0.0,
            "end_s": 0.0,
            "title": "El producto del video no coincide con la ficha",
            "reason": (
                "El reloj de pulsera plateado con esfera negra que aparece en el video "
                "difiere del reloj de pulsera correspondiente que se vende en cuanto al diseño de la esfera."
            ),
            "recommendation": "Corta o rehaz el tramo.",
            "metrics": {"differences": ["diseño de la esfera", "números 12/3/6/9", "anillo interior"]},
        }
    ]
    prompt = build_improvement_prompt(_report(findings, metadata={"duration_s": 15.0}))
    keep_section = prompt.split("3. Cambios por tramo")[0]
    assert "0:00.0" not in keep_section or "no tiene hallazgos" not in keep_section
    assert "De 0:00.0 a 0:14.0: consérvalo. Este tramo no tiene hallazgos." not in prompt
    assert "De 0:00.0 a 0:15.0: consérvalo. Este tramo no tiene hallazgos." not in prompt
    assert "diseño de la esfera" in prompt
    assert "subesferas" not in prompt
    assert "ventana de fecha" not in prompt
    assert "9:16" not in prompt
    assert "vertical" not in prompt.lower()


def test_product_mismatch_prompt_does_not_invent_subdials_or_date():
    findings = [
        {
            "id": "product-mismatch-1",
            "module": "product",
            "type": "product_mismatch",
            "severity": "alto",
            "cuenta_en_riesgo": True,
            "start_s": 2.5,
            "end_s": 2.5,
            "title": "El producto del video no coincide con la ficha",
            "reason": "El reloj plateado del video difiere en el diseño de la esfera.",
            "recommendation": "Copia la esfera de la ficha.",
            "metrics": {"differences": ["diseño de la esfera"]},
        }
    ]
    prompt = build_improvement_prompt(_report(findings, metadata={"duration_s": 12.0}))
    assert "subesferas" not in prompt
    assert "ventana de fecha" not in prompt
    assert "diseño de la esfera" in prompt
    assert "9:16" not in prompt


def test_high_safety_without_findings_lists_a_small_optional_improvement():
    report = _report([], global_risk_score=0, safety_score=100)
    text = build_improvement_prompt(report)
    assert "puede quedarse como está" in text
    assert "No hay cambios obligatorios." in text
    assert "Si quieres pulirlo" in text
    assert "En pantalla se leyó" not in text
