import json
import time
from pathlib import Path

from app.openai_chat import post_chat_completions
from app.prompt_correccion import (
    MAX_PROMPT_CHARS,
    NOTICE_CALL_FAILED,
    NOTICE_NO_KEY,
    attach_prompt_correction,
    contains_at_tag,
    contains_forbidden_aspect,
    enforce_prompt_rules,
    prompt_model,
    sanitize_generated_text,
)
from app.prompt_mejora import build_improvement_prompt
from tests.test_motion import _write_mp4, blank, draw_watch


def _report(**overrides) -> dict:
    report = {
        "filename": "reloj.mp4",
        "summary": "Hay un desajuste de esfera.",
        "global_risk_score": 62,
        "metadata": {"duration_s": 8},
        "findings": [
            {
                "id": "product-mismatch-1",
                "module": "product",
                "type": "product_mismatch",
                "severity": "alto",
                "start_s": 1.7,
                "end_s": 1.9,
                "title": "El producto no coincide con la ficha",
                "reason": "La esfera cambió de diseño.",
                "recommendation": "Rehaz el plano.",
                "evidence": [],
            }
        ],
        "checklist": [{"id": "producto", "text": "Comparar el producto", "state": "hecho"}],
        "modules": {
            "visual": {"participation": {"detail": "La pose casi no cambia."}, "findings": []},
            "product": {"comparison": {"pairs": [], "references": []}, "findings": []},
            "audio": {"ocr_fragments": [], "transcript": {"text": "", "segments": []}},
        },
        "policies": [],
        "prompt_entrada": "",
    }
    report.update(overrides)
    if not report.get("prompt_mejora"):
        report["prompt_mejora"] = build_improvement_prompt(report)
    return report


def _generation(prompt: str) -> str:
    if prompt.lstrip().startswith("Variants:") and "Shot sequence:" in prompt:
        return prompt
    return (
        "Variants:\n"
        "1) Silver with black dial (plateado negro): silver case and silver steel bracelet, "
        "black dial, numerals 12/3/6/9, thin stick indices, CURREN logo horizontal below 12.\n\n"
        "Scene:\n"
        "Product video generated from scratch. A real hand turns the watch.\n\n"
        "Shot sequence:\n"
        "From 0:00.0 to 0:08.0: continuous close-up. On screen: Variant 1 (Silver with black dial). "
        "The hand holds and turns the watch.\n\n"
        "Requirements:\n"
        "- A real hand moves the product in a continuous shot.\n"
        "- The product is identical to the listing in every frame.\n"
        "- No morphing.\n"
        "- No static end card.\n\n"
        "Style:\n"
        "Clear product light, simple background.\n\n"
        + prompt
    )


def _ok_payload(prompt: str, analisis: str = "La esfera se deformó porque el prompt no fijó el diseño.") -> dict:
    return {
        "status": "ok",
        "model": "gpt-5.4",
        "payload": {
            "analisis": analisis,
            "prompt_corregido": _generation(prompt),
            "cambios": ["Se fijó el diseño de la esfera según la foto del SKU."],
        },
    }


def test_prompt_model_resolution_order(monkeypatch):
    from app.config import get_settings

    monkeypatch.delenv("MARCO_PROMPT_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_VISION_MODEL", raising=False)
    get_settings.cache_clear()
    assert prompt_model() == "gpt-5.4"

    monkeypatch.setenv("OPENAI_VISION_MODEL", "gpt-5.4")
    get_settings.cache_clear()
    assert prompt_model() == "gpt-5.4"

    monkeypatch.setenv("OPENAI_VISION_MODEL", "otro-modelo")
    get_settings.cache_clear()
    assert prompt_model() == "gpt-5.4"

    monkeypatch.setenv("MARCO_PROMPT_MODEL", "modelo-prompt")
    get_settings.cache_clear()
    assert prompt_model() == "modelo-prompt"
    get_settings.cache_clear()


def test_chat_retries_without_temperature_and_swaps_max_tokens(monkeypatch):
    calls: list[dict] = []

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(dict(json or {}))
        body = json or {}
        if "temperature" in body:
            return FakeResponse(400, {"error": {"message": "Unsupported parameter: temperature", "param": "temperature"}})
        if "max_tokens" in body:
            return FakeResponse(
                400,
                {"error": {"message": "Unsupported parameter: max_tokens. Use max_completion_tokens.", "param": "max_tokens"}},
            )
        return FakeResponse(200, {"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr("app.openai_chat.httpx.post", fake_post)
    response = post_chat_completions(
        "sk-test",
        {"model": "gpt-5.4", "messages": [], "temperature": 0.2, "max_tokens": 800},
    )
    assert response.status_code == 200
    assert len(calls) >= 2
    assert "temperature" not in calls[-1]
    assert "max_tokens" not in calls[-1]
    assert calls[-1]["max_completion_tokens"] == 800


def test_sanitize_strips_aspect_and_at_tags():
    raw = "Video vertical 9:16 del reloj @imagen1 con esfera negra. Formato 9 : 16."
    cleaned = sanitize_generated_text(raw)
    assert "9:16" not in cleaned
    assert "9 : 16" not in cleaned
    assert "@imagen1" not in cleaned
    assert "reloj" in cleaned
    assert not contains_forbidden_aspect(cleaned)
    assert not contains_at_tag(cleaned)


def test_enforce_trims_to_4000_and_strips_forbidden_text():
    long_prompt = ("Plano continuo de la mano con el reloj. " * 200) + " vertical 9:16 @sku"
    cleaned = enforce_prompt_rules(long_prompt)
    assert len(cleaned) <= MAX_PROMPT_CHARS
    assert "9:16" not in cleaned
    assert "@sku" not in cleaned


def test_model_output_is_retried_until_rules_hold():
    calls = {"n": 0}

    def fake(_content):
        calls["n"] += 1
        if calls["n"] == 1:
            return _ok_payload("Toma vertical 9:16 del reloj @foto1 " + ("detalle " * 20))
        return _ok_payload(
            "Continuous close-up. The CURREN watch with silver case and black dial stays identical. "
            "The hand turns the case. No static end card."
        )

    updated = attach_prompt_correction(
        _report(prompt_entrada="Haz un reloj bonito"),
        original_prompt="Haz un reloj bonito",
        call_fn=fake,
    )
    block = updated["prompt_correccion"]
    assert calls["n"] >= 2
    assert block["status"] == "ok"
    assert "9:16" not in block["prompt_corregido"]
    assert "@" not in block["prompt_corregido"]
    assert len(block["prompt_corregido"]) <= MAX_PROMPT_CHARS
    assert block["cambios"]
    assert updated["prompt_entrada"] == "Haz un reloj bonito"
    assert updated["global_risk_score"] == 62


def test_overlong_prompt_is_retried_or_trimmed():
    calls = {"n": 0}

    def fake(_content):
        calls["n"] += 1
        if calls["n"] == 1:
            return _ok_payload("Mano y reloj. " * 400)
        return _ok_payload("Continuous shot of the hand turning the listing watch, identical in every frame.")

    updated = attach_prompt_correction(_report(), original_prompt="", call_fn=fake)
    prompt = updated["prompt_correccion"]["prompt_corregido"]
    assert calls["n"] >= 2
    assert len(prompt) <= MAX_PROMPT_CHARS
    assert updated["prompt_correccion"]["sin_prompt_original"] is True
    assert "No pegaste el prompt" in updated["prompt_correccion"]["analisis"]


def test_fallback_without_api_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    updated = attach_prompt_correction(_report(), original_prompt="Prompt original")
    block = updated["prompt_correccion"]
    assert block["status"] == "fallback"
    assert block["source"] == "plantilla"
    assert NOTICE_NO_KEY in block["notice"]
    assert block["prompt_corregido"]
    assert block["prompt_corregido"].lstrip().startswith("Variants:")
    assert "consérvalo" not in block["prompt_corregido"]
    assert "9:16" not in block["prompt_corregido"]
    get_settings.cache_clear()


def test_fallback_when_call_fails():
    def fake(_content):
        return {"status": "error", "detail": "El modelo gpt-5.4 respondió HTTP 500. modelo_ocupado", "payload": None}

    updated = attach_prompt_correction(_report(), original_prompt="Uno", call_fn=fake)
    block = updated["prompt_correccion"]
    assert block["status"] == "fallback"
    assert "HTTP 500" in block["notice"]
    assert "modelo_ocupado" in block["notice"]
    assert block["prompt_corregido"].lstrip().startswith("Variants:")


def test_prompt_step_ignores_allow_external_ai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    from app.config import default_thresholds, get_settings

    get_settings.cache_clear()
    thresholds = default_thresholds()
    assert thresholds["allow_external_ai"] is False
    calls = {"n": 0}

    def fake(_content):
        calls["n"] += 1
        return _ok_payload(
            "Continuous shot. The hand turns the listing watch. No static end card."
        )

    updated = attach_prompt_correction(_report(), original_prompt="Original", call_fn=fake)
    assert calls["n"] >= 1
    assert updated["prompt_correccion"]["status"] == "ok"
    get_settings.cache_clear()


def test_spanish_model_prompt_is_retried_or_repaired():
    calls = {"n": 0}

    def fake(_content):
        calls["n"] += 1
        return {
            "status": "ok",
            "model": "gpt-5.4",
            "payload": {
                "analisis": "El diseño no estaba fijo.",
                "prompt_corregido": (
                    "Variantes:\n1) Plateado con esfera negra: caja y correa del color de esa variante.\n\n"
                    "Escena:\nPlano continuo de la mano con el reloj."
                ),
                "cambios": ["Se fijó la esfera."],
            },
        }

    updated = attach_prompt_correction(_report(), original_prompt="Haz un reloj", call_fn=fake)
    prompt = updated["prompt_correccion"]["prompt_corregido"]
    assert calls["n"] >= 1
    assert prompt.lstrip().startswith("Variants:")
    assert "color of that variant" not in prompt
    assert "del color de esa variante" not in prompt


def test_edit_language_and_missing_variants_are_retried_or_repaired():
    calls = {"n": 0}

    def fake(_content):
        calls["n"] += 1
        if calls["n"] == 1:
            return _ok_payload("De 0:00 a 0:10: consérvalo. Corta o rehaz este tramo.")
        return {
            "status": "ok",
            "model": "gpt-5.4",
            "payload": {
                "analisis": "El prompt no fijó las variantes.",
                "prompt_corregido": "La mano gira el reloj plateado hasta el final.",
                "cambios": ["Se describió la esfera."],
            },
        }

    updated = attach_prompt_correction(_report(), original_prompt="Original", call_fn=fake)
    prompt = updated["prompt_correccion"]["prompt_corregido"]
    assert calls["n"] >= 2
    assert prompt.lstrip().startswith("Variants:")
    assert "consérvalo" not in prompt
    assert "Corta o rehaz" not in prompt
    assert len(prompt) <= MAX_PROMPT_CHARS


def test_last_attempt_strips_forbidden_text_instead_of_keeping_it():
    def fake(_content):
        return _ok_payload("Video vertical 9:16 @ref del reloj plateado con esfera negra y mano en movimiento.")

    updated = attach_prompt_correction(_report(), original_prompt="Original", call_fn=fake)
    prompt = updated["prompt_correccion"]["prompt_corregido"]
    assert "9:16" not in prompt
    assert "@ref" not in prompt
    assert len(prompt) <= MAX_PROMPT_CHARS


def _static(path: Path) -> None:
    frame = draw_watch(blank(w=360, h=640, color=(24, 28, 36)), (50, 160, 200))
    _write_mp4(path, [frame] * (25 * 3), fps=25)


def test_generation_prompt_persists_on_the_analysis(client, tmp_path: Path):
    path = tmp_path / "foto.mp4"
    _static(path)
    uploaded = client.post("/api/videos", files={"file": ("foto.mp4", path.read_bytes(), "video/mp4")})
    assert uploaded.status_code == 200, uploaded.text
    video = uploaded.json()
    original = "Primer plano del CURREN 8321 plateado, esfera negra, la mano gira la caja."
    started = client.post(
        f"/api/videos/{video['id']}/analyze",
        json={"generation_prompt": original},
    )
    assert started.status_code == 200, started.text
    analysis_id = started.json()["analysis_id"]
    report = None
    for _ in range(120):
        current = client.get(f"/api/analyses/{analysis_id}").json()
        if current["status"] in {"done", "error"}:
            report = current
            break
        time.sleep(0.5)
    assert report is not None
    assert report["status"] == "done", report.get("error")
    body = report["report"]
    assert body["prompt_entrada"] == original
    assert body["prompt_correccion"]["status"] == "fallback"
    assert NOTICE_NO_KEY in body["prompt_correccion"]["notice"]
    again = client.get(f"/api/analyses/{analysis_id}").json()
    assert again["report"]["prompt_entrada"] == original
    stored = json.dumps(again["report"], ensure_ascii=False)
    assert original in stored
