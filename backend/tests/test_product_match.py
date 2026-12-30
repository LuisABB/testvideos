from pathlib import Path

import cv2
import numpy as np

from app.config import default_thresholds
from app.pipeline import run_analysis
from app.product_match import (
    apply_vision_pairings,
    closest_reference,
    compare_product,
    findings_from_payload,
    pairing_candidates,
    pick_representative_frames,
    pick_sharp_frames,
    product_region_crop,
    product_vision_model,
    select_references_for_vision,
    variant_key,
)
from app.prompt_mejora import build_improvement_prompt
from app.report import build_report, safety_from_risk, safety_label
from tests.test_motion import _write_mp4, blank, draw_watch


def _jpeg(path: Path, color: tuple[int, int, int]) -> Path:
    image = np.zeros((240, 240, 3), dtype=np.uint8)
    image[:] = color
    cv2.circle(image, (120, 120), 70, (20, 20, 20), -1)
    cv2.imwrite(str(path), image)
    return path


def _mismatch_payload() -> dict:
    return {
        "match": False,
        "severity": "alto",
        "mismatches": [
            {
                "timestamp_s": 1.2,
                "variant": "reloj plateado con esfera negra",
                "differences": ["diseño de la esfera", "subesferas", "ventana de fecha"],
                "reason_es": (
                    "El reloj de pulsera plateado con esfera negra que aparece en el video "
                    "difiere del reloj de pulsera correspondiente que se vende en cuanto al diseño de la esfera."
                ),
            }
        ],
        "notes": "La esfera del video es minimalista y no copia la de la ficha.",
    }


def test_closest_reference_prefers_similar_color():
    gold = np.zeros((80, 80, 3), dtype=np.uint8)
    gold[:] = (20, 180, 220)
    silver = np.zeros((80, 80, 3), dtype=np.uint8)
    silver[:] = (190, 190, 190)
    frame = silver.copy()
    chosen = closest_reference(
        frame,
        [("gold", gold, "/gold.jpg"), ("silver", silver, "/silver.jpg")],
    )
    assert chosen is not None
    assert chosen[0] == "silver"


def test_pick_sharp_frames_prefers_detail():
    blur = np.full((80, 80, 3), 40, dtype=np.uint8)
    sharp = blur.copy()
    cv2.rectangle(sharp, (10, 10), (70, 70), (255, 255, 255), 2)
    cv2.line(sharp, (10, 40), (70, 40), (0, 0, 0), 1)
    chosen = pick_sharp_frames({0.0: blur, 1.0: sharp, 1.2: sharp}, limit=2)
    assert chosen
    assert any(stamp in {1.0, 1.2} for stamp, _frame, _score in chosen)


def test_mocked_mismatch_raises_risk_and_feeds_prompt(tmp_path: Path):
    ref = _jpeg(tmp_path / "ficha.jpg", (180, 180, 190))
    frame = np.zeros((240, 240, 3), dtype=np.uint8)
    frame[:] = (30, 30, 30)
    cv2.circle(frame, (120, 120), 60, (200, 200, 200), -1)

    def fake_vision(_refs, _frames):
        return {"status": "ok", "detail": "visión simulada", "payload": _mismatch_payload()}

    product = compare_product(
        [("ref01", ref, "https://tienda.example/ficha.jpg")],
        {1.2: frame, 2.0: frame},
        tmp_path / "evidence",
        "analisis1",
        4.0,
        "https://tienda.example/producto/modelo/",
        vision_fn=fake_vision,
    )
    assert product["status"] == "ok"
    assert product["findings"]
    finding = product["findings"][0]
    assert finding["type"] == "product_mismatch"
    assert "diseño de la esfera" in finding["reason"]
    assert product["comparison"]["pairs"]
    assert product["risk_score"] == 62

    video = {
        "id": "v",
        "filename": "clip.mp4",
        "duration_s": 4.0,
        "width": 360,
        "height": 640,
        "fps": 25,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "h264",
        "audio_codec": "",
        "size_bytes": 1,
        "parent_id": None,
    }
    motion = {
        "duration_s": 4.0,
        "real_motion_s": 3.5,
        "cut_s": 0.0,
        "cut_count": 0,
        "shot_count": 1,
        "transition_count": 0,
        "static_ratio": 0.05,
        "repeated_frame_ratio": 0.0,
        "low_variation_s": 0.2,
        "longest_low_variation_s": 0.2,
        "slideshow": False,
        "interval_counts": {},
        "segments": [],
        "shots": [],
        "loop_observation": None,
        "component_sum": 4.0,
        "components": {},
        "risk_score": 4.0,
        "technical_severity_peak": 4.0,
        "score_formula": "El riesgo visual mostrado es 4.00.",
        "category": "sin_alertas_importantes",
        "confidence": 1.0,
        "confidence_formula": "muestreo",
        "participation": {
            "available": True,
            "discount_static_peak": True,
            "real_presenter_motion": True,
            "detail": "Hay movimiento.",
            "still_frame_risk": 0,
        },
        "findings": [],
    }
    empty = {
        "status": "ok",
        "detail": "",
        "risk_score": 0,
        "formula": "",
        "category": "sin_alertas_importantes",
        "findings": [],
        "notes": [],
        "ocr_status": "ok",
    }
    audio = {
        "status": "ok",
        "detail": "",
        "findings": [],
        "notes": [],
        "has_audio": False,
        "silence": None,
        "transcript": {"status": "unavailable", "detail": "sin transcripción", "text": "", "segments": []},
        "music": {"available": False, "detail": ""},
    }
    report = build_report(
        video,
        "analisis1",
        motion,
        empty,
        empty,
        audio,
        [],
        [],
        default_thresholds(),
        [],
        product=product,
    )
    assert report["global_risk_score"] >= 62
    assert report["safety_score"] == safety_from_risk(report["global_risk_score"])
    assert report["safety_score"] < 50
    assert safety_label(report["global_risk_score"]) == "Riesgo alto"
    assert report["modules"]["product"]["findings"]
    prompt = report["prompt_mejora"]
    assert "1.2" in prompt or "0:01.2" in prompt
    assert "esfera" in prompt.lower()
    assert "9:16" not in prompt
    assert "Formato vertical" not in prompt
    checklist = {item["id"]: item["state"] for item in report["checklist"]}
    assert checklist["producto"] == "hecho"
    pending_ids = {item["id"] for item in report["comprobaciones_pendientes"]}
    assert "producto" not in pending_ids


def test_missing_api_key_keeps_comparison_without_changing_risk(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    ref = _jpeg(tmp_path / "ficha.jpg", (180, 180, 190))
    frame = np.zeros((120, 120, 3), dtype=np.uint8)
    product = compare_product(
        [("ref01", ref, "https://tienda.example/ficha.jpg")],
        {0.5: frame},
        tmp_path / "evidence",
        "analisis2",
        2.0,
        "https://tienda.example/producto/modelo/",
    )
    assert product["status"] == "unavailable"
    assert "OPENAI_API_KEY" in product["detail"]
    assert product["risk_score"] is None
    assert product["findings"] == []
    assert product["comparison"]["pairs"]
    get_settings.cache_clear()


def test_analysis_without_product_url_keeps_offline_report(tmp_path: Path):
    path = tmp_path / "mano.mp4"
    frames = []
    for index in range(25 * 4):
        canvas = draw_watch(blank(w=360, h=640, color=(24, 28, 36)), (40 + (index % 12), 180, 180))
        frames.append(canvas)
    _write_mp4(path, frames, fps=25)
    video = {
        "id": "voff",
        "filename": "mano.mp4",
        "duration_s": 4.0,
        "width": 360,
        "height": 640,
        "fps": 25,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "mp4v",
        "audio_codec": "",
        "size_bytes": path.stat().st_size,
        "parent_id": None,
    }

    def progress(_value, _label):
        return None

    report = run_analysis(video, "sin-ficha", path, tmp_path / "ev", default_thresholds(), progress)
    assert "product" not in report["modules"]
    assert "9:16" not in (report.get("prompt_mejora") or "")


def test_pipeline_uses_selected_references_and_mocked_vision(tmp_path: Path):
    path = tmp_path / "mano.mp4"
    frames = []
    for index in range(25 * 3):
        frames.append(draw_watch(blank(w=360, h=640, color=(24, 28, 36)), (50, 180, 180)))
    _write_mp4(path, frames, fps=25)
    ref = _jpeg(tmp_path / "ficha.jpg", (200, 200, 210))
    video = {
        "id": "vprod",
        "filename": "mano.mp4",
        "duration_s": 3.0,
        "width": 360,
        "height": 640,
        "fps": 25,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "mp4v",
        "audio_codec": "",
        "size_bytes": path.stat().st_size,
        "parent_id": None,
    }

    def progress(_value, _label):
        return None

    def fake_vision(_refs, _frames):
        return {"status": "ok", "detail": "visión simulada", "payload": _mismatch_payload()}

    report = run_analysis(
        video,
        "con-ficha",
        path,
        tmp_path / "ev2",
        default_thresholds(),
        progress,
        product_refs=[("ref01", ref, "https://tienda.example/ficha.jpg")],
        product_url="https://tienda.example/producto/modelo/",
        vision_fn=fake_vision,
    )
    assert report["modules"]["product"]["status"] == "ok"
    assert any(item["type"] == "product_mismatch" for item in report["findings"])
    assert report["global_risk_score"] >= 62
    assert report["safety_label"] == "Riesgo alto"
    assert "listing" in report["prompt_mejora"].lower() or "Variant " in report["prompt_mejora"]
    assert "dial" in report["prompt_mejora"].lower() or "Variants:" in report["prompt_mejora"]
    assert report["prompt_mejora"].lstrip().startswith("Variants:")
    assert "consérvalo" not in report["prompt_mejora"]
    assert report["modules"]["product"]["comparison"]["pairs"]


def test_findings_from_payload_mirror_listing_language():
    findings = findings_from_payload(_mismatch_payload(), 5)
    assert findings[0]["reason"].startswith("El reloj de pulsera plateado")
    prompt = build_improvement_prompt(
        {
            "metadata": {"duration_s": 5},
            "findings": findings,
            "policies": [],
            "modules": {"audio": {"ocr_fragments": [], "transcript": {"text": "", "segments": []}}},
        }
    )
    assert "0:01.2" in prompt
    assert "listing" in prompt.lower() or "0:01.2" in prompt


def _front_watch(color: tuple[int, int, int], size: int = 240) -> np.ndarray:
    image = np.full((size, size, 3), 245, dtype=np.uint8)
    cv2.circle(image, (size // 2, size // 2), int(size * 0.32), color, -1)
    cv2.circle(image, (size // 2, size // 2), int(size * 0.32), (30, 30, 30), 3)
    cv2.circle(image, (size // 2, size // 2), int(size * 0.22), (40, 40, 40), 1)
    for angle in range(0, 360, 30):
        rad = np.deg2rad(angle)
        x = int(size // 2 + np.cos(rad) * size * 0.26)
        y = int(size // 2 + np.sin(rad) * size * 0.26)
        cv2.circle(image, (x, y), 3, (20, 20, 20), -1)
    return image


def _clasp_photo(size: int = 240) -> np.ndarray:
    image = np.full((size, size, 3), (40, 50, 70), dtype=np.uint8)
    for y in range(30, size - 20, 18):
        cv2.rectangle(image, (40, y), (size - 40, y + 10), (170, 170, 180), -1)
    cv2.putText(image, "BROCHE", (50, size - 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (240, 240, 240), 2)
    return image


def _spec_card(size: int = 240) -> np.ndarray:
    image = np.full((size, size, 3), 250, dtype=np.uint8)
    for y in range(24, size - 16, 16):
        cv2.rectangle(image, (18, y), (size - 18, y + 6), (30, 30, 30), -1)
    return image


def _group_shot(size: int = 240) -> np.ndarray:
    image = np.full((size, size, 3), 235, dtype=np.uint8)
    colors = [(20, 180, 220), (180, 80, 20), (30, 30, 30), (190, 190, 190), (80, 80, 90)]
    for index, color in enumerate(colors):
        cv2.circle(image, (28 + index * 44, size // 2), 18, color, -1)
        cv2.circle(image, (28 + index * 44, size // 2), 18, (20, 20, 20), 2)
    return image


def _save(path: Path, image: np.ndarray) -> Path:
    cv2.imwrite(str(path), image)
    return path


def test_variant_key_groups_curren_filenames():
    assert variant_key("https://tienda.example/wp-content/uploads/2019/11/moond3.jpg") == "moond"
    assert variant_key("https://tienda.example/wp-content/uploads/2019/11/moond2-1.jpg") == "moond"
    assert variant_key("https://tienda.example/wp-content/uploads/2024/04/8321pn1.jpg") == "8321pn"
    assert variant_key("https://tienda.example/wp-content/uploads/2019/11/moonp5-1.jpg") == "moonp"
    assert variant_key("https://tienda.example/wp-content/uploads/2019/11/portada321.png") == "portada"


def test_select_references_keeps_every_variant_and_skips_clasp(tmp_path: Path):
    photos = [
        ("ref01", _save(tmp_path / "moond3.jpg", _front_watch((20, 180, 220))), "https://cdn.example/moond3.jpg"),
        ("ref06", _save(tmp_path / "moond1.jpg", _clasp_photo()), "https://cdn.example/moond1.jpg"),
        ("ref08", _save(tmp_path / "moond2.jpg", _front_watch((20, 180, 220))), "https://cdn.example/moond2-1.jpg"),
        ("ref09", _save(tmp_path / "moona.jpg", _front_watch((180, 70, 20))), "https://cdn.example/moona.jpg"),
        ("ref16", _save(tmp_path / "moonn.jpg", _front_watch((25, 25, 25))), "https://cdn.example/moonn.jpg"),
        ("ref24", _save(tmp_path / "moonp.jpg", _front_watch((190, 190, 195))), "https://cdn.example/moonp.jpg"),
        ("ref28", _save(tmp_path / "moonp3.jpg", _clasp_photo()), "https://cdn.example/moonp3.jpg"),
        ("ref31", _save(tmp_path / "8321pn.jpg", _front_watch((50, 50, 55))), "https://cdn.example/8321pn.jpg"),
        ("ref32", _save(tmp_path / "8321pn1.jpg", _front_watch((50, 50, 55))), "https://cdn.example/8321pn1.jpg"),
        ("ref33", _save(tmp_path / "spec.jpg", _spec_card()), "https://cdn.example/moonn9.jpg"),
        ("ref35", _save(tmp_path / "portada.jpg", _group_shot()), "https://cdn.example/portada321.png"),
    ]
    loaded = []
    for ref_id, path, source in photos:
        loaded.append((ref_id, cv2.imread(str(path)), source))
    chosen = select_references_for_vision(loaded)
    ids = {item[0] for item in chosen}
    sources = " ".join(item[2] for item in chosen)
    assert "8321pn" in sources
    assert any(variant_key(item[2]) == "moond" for item in chosen)
    assert any(variant_key(item[2]) == "moona" for item in chosen)
    assert any(variant_key(item[2]) == "moonn" for item in chosen)
    assert any(variant_key(item[2]) == "moonp" for item in chosen)
    assert "ref06" not in ids
    assert "ref28" not in ids
    assert "ref33" not in ids


def test_pick_representative_frames_covers_middle_closeups():
    frames = {}
    group = _group_shot(160)
    # Planos de grupo muy nítidos al inicio y al final, como en la prueba en vivo.
    sharp_group = group.copy()
    cv2.rectangle(sharp_group, (4, 4), (156, 156), (0, 0, 0), 2)
    for stamp in (0.0, 1.0, 14.0, 14.97):
        frames[stamp] = sharp_group
    frames[2.5] = _front_watch((50, 50, 55), 160)
    frames[4.5] = _front_watch((180, 70, 20), 160)
    frames[7.0] = _front_watch((20, 180, 220), 160)
    frames[8.5] = _front_watch((25, 25, 25), 160)
    frames[11.0] = _front_watch((190, 190, 195), 160)
    chosen = pick_representative_frames(frames, limit=8)
    stamps = [stamp for stamp, _frame, _score in chosen]
    assert any(2.0 <= stamp <= 3.5 for stamp in stamps)
    assert any(abs(stamp - 4.5) < 0.2 for stamp in stamps)
    assert any(abs(stamp - 7.0) < 0.2 for stamp in stamps)
    assert any(abs(stamp - 8.5) < 0.2 for stamp in stamps)
    assert min(stamps) <= 1.0
    assert max(stamps) >= 14.0


def _variant_watch(case: tuple[int, int, int], dial: tuple[int, int, int], size: int = 240, studio: bool = True) -> np.ndarray:
    background = 250 if studio else (70, 78, 92)
    image = np.full((size, size, 3), background, dtype=np.uint8)
    radius = 0.34 if studio else 0.30
    cv2.circle(image, (size // 2, size // 2), int(size * radius), case, -1)
    cv2.circle(image, (size // 2, size // 2), int(size * 0.24), dial, -1)
    return image


def _video_variant(case: tuple[int, int, int], dial: tuple[int, int, int], size: int = 240) -> np.ndarray:
    image = np.full((size, size, 3), (36, 42, 55), dtype=np.uint8)
    cv2.rectangle(image, (40, 150), (200, 230), (90, 120, 160), -1)
    cv2.circle(image, (size // 2, size // 2 - 10), int(size * 0.28), case, -1)
    cv2.circle(image, (size // 2, size // 2 - 10), int(size * 0.20), dial, -1)
    return image


CURREN_VARIANTS = {
    "gold_white": ((20, 180, 220), (230, 230, 235)),
    "blue": ((180, 80, 20), (40, 40, 90)),
    "black": ((25, 25, 25), (20, 20, 20)),
    "silver_white": ((190, 190, 195), (235, 235, 240)),
    "silver_black": ((80, 80, 90), (25, 25, 25)),
}


def test_pairing_matches_each_curren_variant_not_the_same_front_photo():
    refs = []
    for name, (case, dial) in CURREN_VARIANTS.items():
        # La plata/blanco es la foto de estudio más frontal; el resto son de estilo de vida.
        studio = name == "silver_white"
        refs.append((name, _variant_watch(case, dial, studio=studio), f"/{name}.jpg"))
    paired = []
    for name, (case, dial) in CURREN_VARIANTS.items():
        chosen = closest_reference(_video_variant(case, dial), refs)
        assert chosen is not None
        paired.append(chosen[0])
        assert chosen[0] == name
    assert len(set(paired)) == len(CURREN_VARIANTS)


def test_front_bonus_only_breaks_ties_between_similar_colors():
    gold = _variant_watch((20, 180, 220), (230, 230, 235), studio=False)
    silver_front = _variant_watch((190, 190, 195), (235, 235, 240), studio=True)
    frame = _video_variant((20, 180, 220), (230, 230, 235))
    chosen = closest_reference(
        frame,
        [("gold", gold, "/gold.jpg"), ("silver", silver_front, "/silver.jpg")],
    )
    assert chosen is not None
    assert chosen[0] == "gold"


def test_group_frame_pairs_with_group_photo():
    group = _group_shot()
    refs = [
        ("gold", _variant_watch((20, 180, 220), (230, 230, 235)), "/gold.jpg", "https://cdn.example/moond3.jpg"),
        ("silver", _variant_watch((190, 190, 195), (235, 235, 240)), "/silver.jpg", "https://cdn.example/moonp.jpg"),
        ("group", group, "/group.jpg", "https://cdn.example/portada321.png"),
    ]
    frame = group.copy()
    frame[:] = np.clip(frame.astype(np.int16) - 8, 0, 255).astype(np.uint8)
    chosen = closest_reference(frame, refs)
    assert chosen is not None
    assert chosen[0] == "group"


def test_vision_pairings_override_fallback_when_ids_are_known(tmp_path: Path):
    gold = _save(tmp_path / "gold.jpg", _variant_watch((20, 180, 220), (230, 230, 235)))
    silver = _save(tmp_path / "silver.jpg", _variant_watch((190, 190, 195), (235, 235, 240)))
    frames = {
        1.0: _video_variant((20, 180, 220), (230, 230, 235)),
        2.0: _video_variant((190, 190, 195), (235, 235, 240)),
    }

    def fake_vision(_refs, sent_frames):
        pairings = []
        for stamp, _frame in sent_frames:
            pairings.append(
                {
                    "timestamp_s": stamp,
                    "reference_id": "gold" if stamp < 1.5 else "silver",
                    "variant": "oro esfera blanca" if stamp < 1.5 else "plata esfera blanca",
                    "group_shot": False,
                }
            )
        return {
            "status": "ok",
            "detail": "visión simulada",
            "payload": {"match": True, "severity": "none", "mismatches": [], "pairings": pairings, "notes": "ok"},
        }

    product = compare_product(
        [("gold", gold, "https://cdn.example/moond3.jpg"), ("silver", silver, "https://cdn.example/moonp.jpg")],
        frames,
        tmp_path / "evidence",
        "pair-vision",
        3.0,
        "https://tienda.example/producto/modelo/",
        vision_fn=fake_vision,
    )
    pairs = {round(item["t"], 1): item["reference_id"] for item in product["comparison"]["pairs"]}
    assert pairs[1.0] == "gold"
    assert pairs[2.0] == "silver"


def test_uploaded_photos_are_noted_in_the_report(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    ref = _save(tmp_path / "subida.jpg", _variant_watch((190, 190, 195), (235, 235, 240)))
    product = compare_product(
        [("up01", ref, "upload://ficha.jpg")],
        {0.5: _video_variant((190, 190, 195), (235, 235, 240))},
        tmp_path / "evidence-up",
        "analisis-up",
        2.0,
        "",
        reference_origin="upload",
    )
    assert "fotos de la ficha que subiste" in product["detail"]
    assert product["comparison"]["origin_note"]
    assert product["comparison"]["pairs"]
    get_settings.cache_clear()


def test_pairing_candidates_keep_lifestyle_variant_and_drop_clasp():
    refs = [
        ("gold", _variant_watch((20, 180, 220), (230, 230, 235), studio=False), "/gold.jpg"),
        ("clasp", _clasp_photo(), "/clasp.jpg"),
        ("spec", _spec_card(), "/spec.jpg"),
        ("silver", _variant_watch((190, 190, 195), (235, 235, 240), studio=True), "/silver.jpg"),
        ("group", _group_shot(), "/group.jpg"),
    ]
    ids = {item[0] for item in pairing_candidates(refs)}
    assert "gold" in ids
    assert "silver" in ids
    assert "group" in ids
    assert "clasp" not in ids
    assert "spec" not in ids


def test_apply_vision_pairings_ignores_unknown_ids():
    refs = [("gold", _variant_watch((20, 180, 220), (230, 230, 235)), "/gold.jpg")]
    pairs = [
        {
            "reference_id": "gold",
            "reference_url": "/gold.jpg",
            "reference_label": "Foto de referencia",
            "frame_url": "/frame.jpg",
            "frame_label": "Cuadro del video",
            "t": 1.0,
        }
    ]
    updated = apply_vision_pairings(
        pairs,
        {"pairings": [{"timestamp_s": 1.0, "reference_id": "no-existe"}]},
        refs,
        refs,
        {1.0: _video_variant((20, 180, 220), (230, 230, 235))},
    )
    assert updated[0]["reference_id"] == "gold"


def test_pairing_prefers_front_photo_over_clasp():
    front = _front_watch((190, 190, 195))
    clasp = _clasp_photo()
    clasp[:] = (190, 190, 195)
    cv2.rectangle(clasp, (30, 80), (210, 160), (160, 160, 170), -1)
    frame = _front_watch((190, 190, 195))
    chosen = closest_reference(
        frame,
        [("clasp", clasp, "/clasp.jpg"), ("front", front, "/front.jpg")],
    )
    assert chosen is not None
    assert chosen[0] == "front"


def test_product_crop_returns_zoomed_region():
    frame = _front_watch((20, 20, 20), 200)
    crop = product_region_crop(frame)
    assert crop.shape[0] >= 200
    assert crop.shape[1] >= 200


def test_product_vision_model_defaults_to_gpt54(monkeypatch):
    monkeypatch.delenv("MARCO_PRODUCT_VISION_MODEL", raising=False)
    monkeypatch.delenv("MARCO_PRODUCT_JUDGE_SECONDARY", raising=False)
    monkeypatch.delenv("MARCO_PRODUCT_JUDGE_PRIMARY", raising=False)
    monkeypatch.delenv("OPENAI_VISION_MODEL", raising=False)
    from app.config import get_settings
    from app.product_judges import judge_primary_model, judge_secondary_model

    get_settings.cache_clear()
    assert product_vision_model() == "gpt-5.4"
    assert judge_secondary_model() == "gpt-5.4"
    assert judge_primary_model() == "claude-opus-5-6"
    monkeypatch.setenv("MARCO_PRODUCT_JUDGE_SECONDARY", "gpt-5.4")
    monkeypatch.setenv("MARCO_PRODUCT_JUDGE_PRIMARY", "claude-opus-5-6")
    get_settings.cache_clear()
    assert judge_secondary_model() == "gpt-5.4"
    assert judge_primary_model() == "claude-opus-5-6"
    get_settings.cache_clear()


def test_checklist_completed_when_vision_ran_without_mismatch(tmp_path: Path):
    ref = _jpeg(tmp_path / "ficha.jpg", (180, 180, 190))
    frame = _front_watch((180, 180, 190))

    def fake_vision(_refs, _frames):
        return {
            "status": "ok",
            "detail": "visión simulada",
            "payload": {"match": True, "severity": "none", "mismatches": [], "notes": "coincide"},
        }

    product = compare_product(
        [("ref01", ref, "https://tienda.example/ficha.jpg")],
        {1.0: frame},
        tmp_path / "evidence",
        "analisis3",
        3.0,
        "https://tienda.example/producto/modelo/",
        vision_fn=fake_vision,
    )
    video = {
        "id": "v",
        "filename": "clip.mp4",
        "duration_s": 3.0,
        "width": 360,
        "height": 640,
        "fps": 25,
        "aspect": "9:16",
        "has_audio": False,
        "video_codec": "h264",
        "audio_codec": "",
        "size_bytes": 1,
        "parent_id": None,
    }
    motion = {
        "duration_s": 3.0,
        "real_motion_s": 2.8,
        "cut_s": 0.0,
        "cut_count": 0,
        "shot_count": 1,
        "transition_count": 0,
        "static_ratio": 0.05,
        "repeated_frame_ratio": 0.0,
        "low_variation_s": 0.2,
        "longest_low_variation_s": 0.2,
        "slideshow": False,
        "interval_counts": {},
        "segments": [],
        "shots": [],
        "loop_observation": None,
        "component_sum": 3.0,
        "components": {},
        "risk_score": 3.0,
        "technical_severity_peak": 3.0,
        "score_formula": "El riesgo visual mostrado es 3.00.",
        "category": "sin_alertas_importantes",
        "confidence": 1.0,
        "confidence_formula": "muestreo",
        "participation": {
            "available": True,
            "discount_static_peak": True,
            "real_presenter_motion": True,
            "detail": "Hay movimiento.",
            "still_frame_risk": 0,
        },
        "findings": [],
    }
    empty = {
        "status": "ok",
        "detail": "",
        "risk_score": 0,
        "formula": "",
        "category": "sin_alertas_importantes",
        "findings": [],
        "notes": [],
        "ocr_status": "ok",
    }
    audio = {
        "status": "ok",
        "detail": "",
        "findings": [],
        "notes": [],
        "has_audio": False,
        "silence": None,
        "transcript": {"status": "unavailable", "detail": "sin transcripción", "text": "", "segments": []},
        "music": {"available": False, "detail": ""},
    }
    report = build_report(
        video,
        "analisis3",
        motion,
        empty,
        empty,
        audio,
        [],
        [],
        default_thresholds(),
        [],
        product=product,
    )
    checklist = {item["id"]: item["state"] for item in report["checklist"]}
    assert checklist["producto"] == "hecho"
