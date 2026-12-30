"""Une las mediciones en un informe. No reescribe el video."""

from __future__ import annotations

from pathlib import Path

from app.audio import analyze_audio, music_status, transcription_status
from app.claims import find_claims
from app.config import get_settings
from app.motion import analyze_video
from app.ocr import ocr_status, read_frames
from app.policy import relate
from app.report import build_report
from app.vision import analyze_external, indicator_score, local_observations, vision_status
from app.media import grab_frames, save_jpeg


def _typo_recommendation(phrase: str) -> str:
    from app.claims import normalize

    if normalize(phrase) == "water resistant":
        return (
            "Contrasta el texto con las especificaciones reales del producto. "
            "El OCR no lo declara verdadero, falso ni infractor."
        )
    return (
        "Relee el texto en pantalla. Si es un error de generación, corrígelo antes de publicar. "
        "Si la frase correcta es una promesa comercial, verifícala con la ficha; el parecido no la da por cierta ni por falsa."
    )


def _claim_findings(claims: dict) -> list[dict]:
    findings = []
    for claim in claims["claims"]:
        times = claim["times"] or [0]
        findings.append(
            {
                "id": f"claim-{claim['group']}",
                "module": "commercial",
                "type": f"claim_{claim['group']}",
                "severity": "revisar",
                "start_s": min(times),
                "end_s": max(times),
                "title": f"Afirmación a verificar: {claim['label']}",
                "reason": (
                    f"Aparece «{', '.join(claim['matches'])}». "
                    + claim["note"]
                    + (f" Ejemplo: {claim['examples'][0]}" if claim["examples"] else "")
                ),
                "recommendation": "Contrasta la frase con la ficha, la garantía y las fotos reales. Si no puedes respaldarla, quítala del video.",
                "confidence": 0.7,
                "confidence_basis": "0.70 fijo: el texto coincidió con el léxico. No es la probabilidad de que la afirmación sea falsa.",
                "metric_name": "tipos_de_afirmacion",
                "metric_value": 1,
                "metric_formula": claims["score_formula"],
                "metrics": {},
                "technical_severity": 20.0,
                "technical_severity_basis": (
                    "20 puntos fijos por tipo de afirmación exacta. "
                    "No indica que la frase sea falsa ni que TikTok vaya a sancionar."
                ),
                "evidence": [],
            }
        )
    for index, typo in enumerate(claims.get("typos") or [], start=1):
        length = max(len(typo["phrase"]), 1)
        closeness = max(0.0, 1.0 - typo["distance"] / length)
        findings.append(
            {
                "id": f"typo-{index}",
                "module": "commercial",
                "type": "typo",
                "severity": "revisar",
                "start_s": typo["t"] if typo["t"] is not None else 0,
                "end_s": typo["t"] if typo["t"] is not None else 0,
                "title": "Posible error de texto",
                "reason": (
                    f"El texto «{typo['seen']}» se parece a «{typo['phrase']}» "
                    f"(distancia de edición {typo['distance']}, grupo {typo['label']}). "
                    + typo["note"]
                    + " No es un dictamen de infracción."
                ),
                "recommendation": _typo_recommendation(typo["phrase"]),
                "confidence": round(max(0.4, closeness), 3),
                "confidence_basis": (
                    "1 − distancia / longitud de la frase de referencia, con suelo 0.40. "
                    "Es la confianza de que hay un error de escritura, no de una sanción."
                ),
                "metric_name": "edit_distance",
                "metric_value": typo["distance"],
                "metric_formula": "Distancia de Levenshtein entre un tramo del texto normalizado y una frase del léxico de longitud parecida.",
                "metrics": {"phrase_length": length},
                "technical_severity": round(min(40.0, closeness * 40.0), 2),
                "technical_severity_basis": (
                    "Como máximo 40. Mide lo cerca que está el texto de una frase conocida. "
                    "No entra en el piso del riesgo visual y no convierte el video en una infracción."
                ),
                "evidence": [],
            }
        )
    return findings


def run_analysis(
    video: dict,
    analysis_id: str,
    video_path: Path,
    evidence_dir: Path,
    settings: dict,
    progress,
    product_refs: list | None = None,
    product_url: str | None = None,
    vision_fn=None,
    reference_origin: str = "url",
    generation_prompt: str | None = None,
    prompt_fn=None,
) -> dict:
    from app.progress import ProgressTracker

    tracker = ProgressTracker(progress, has_product=bool(product_refs))
    tracker.stage("local", 0.0, "Midiendo movimiento y al presentador")
    motion, _samples = analyze_video(
        str(video_path),
        settings,
        progress=lambda sub, detail: tracker.stage("local", sub, detail),
    )
    tracker.stage("frames", 0.0, "Guardando capturas de los tramos marcados")
    evidence_dir.mkdir(parents=True, exist_ok=True)
    times = {0.0, max(0.0, motion["duration_s"] - 0.05)}
    for finding in motion["findings"]:
        times.add(finding["start_s"])
        times.add((finding["start_s"] + finding["end_s"]) / 2)
        times.add(max(finding["start_s"], finding["end_s"] - 0.05))
    # Con ficha, se barre el video a ~10 fps para no saltarse un alzado corto.
    step = 0.1 if product_refs else 1.0
    max_times = 220 if product_refs else 40
    cursor = 0.0
    while cursor < motion["duration_s"] and len(times) < max_times:
        times.add(round(cursor, 3))
        cursor += step
    frames = grab_frames(
        video_path,
        sorted(times),
        progress=lambda sub, detail: tracker.stage("frames", 0.15 + 0.55 * sub, detail),
    )
    evidence_map: dict[str, list] = {}
    for finding in motion["findings"]:
        stamps = [finding["start_s"], (finding["start_s"] + finding["end_s"]) / 2]
        saved = []
        for index, stamp in enumerate(stamps):
            nearest = min(frames, key=lambda item: abs(item - stamp), default=None)
            if nearest is None:
                continue
            name = f"{finding['id']}_{index}.jpg"
            save_jpeg(frames[nearest], evidence_dir / name)
            saved.append({"t": nearest, "url": f"/api/analyses/{analysis_id}/evidence/{name}"})
        finding["evidence"] = saved
        evidence_map[finding["id"]] = saved

    tracker.stage("frames", 0.75, "Leyendo texto en pantalla")
    ocr = read_frames(frames)
    fragments = list(ocr.get("fragments") or [])

    tracker.stage("frames", 0.9, "Revisando audio")
    allow_audio = bool(settings.get("allow_external_transcription"))
    audio_raw = analyze_audio(video_path, video, allow_audio)
    transcript_fragments = []
    for segment in audio_raw["transcript"].get("segments") or []:
        transcript_fragments.append(
            {"t": segment["start_s"], "text": segment["text"], "source": "transcript"}
        )
    if not transcript_fragments and audio_raw["transcript"].get("text"):
        transcript_fragments.append({"t": 0, "text": audio_raw["transcript"]["text"], "source": "transcript"})
    claims = find_claims(fragments + transcript_fragments)
    from app.offplatform import (
        CONTACT_SEVERITY,
        contact_findings,
        find_contact,
        qr_findings,
        scan_qr,
        scan_watermarks,
        watermark_findings,
    )

    contacts = find_contact(fragments + transcript_fragments)
    qr_hits = scan_qr(frames)
    watermark_hits = scan_watermarks(frames) if ocr["status"] == "ok" else []
    for finding in qr_findings(qr_hits) + watermark_findings(watermark_hits):
        motion["findings"].append(finding)
    contact_items = contact_findings(contacts)
    if ocr["status"] == "unavailable" and audio_raw["transcript"]["status"] != "ok":
        commercial_status = "unavailable"
        commercial_score = None
        commercial_category = None
    else:
        commercial_status = "ok"
        commercial_score = claims["risk_score"]
        if contact_items:
            commercial_score = max(float(commercial_score or 0), CONTACT_SEVERITY)
        commercial_category = claims["category"] if not contact_items else "revisar"
    commercial = {
        "status": commercial_status,
        "detail": ocr["detail"] if ocr["status"] != "ok" else "Texto leído en local con Tesseract.",
        "risk_score": commercial_score,
        "formula": claims["score_formula"],
        "category": commercial_category,
        "findings": (_claim_findings(claims) if commercial_status == "ok" else []) + contact_items,
        "notes": [ocr["detail"]]
        + (
            [
                "Hay texto parecido a una frase comercial, pero la coincidencia no es exacta. "
                "Se anota como posible error de escritura, aparte de las afirmaciones a verificar."
            ]
            if claims.get("typos")
            else []
        ),
        "ocr_status": ocr["status"],
    }

    tracker.stage("ai_video", 0.0, "Revisando indicios y políticas")
    aspect_count = sum(1 for item in motion["findings"] if item["type"] == "aspect_change")
    ai_score, ai_category, indicators = indicator_score(motion, aspect_count)
    observations = local_observations(motion)
    vision = vision_status(bool(settings.get("allow_external_ai")))
    model_comment = ""
    vision_detail = "Análisis local de la secuencia. " + vision["detail"]
    if vision["available"]:
        chosen = []
        for finding in motion["findings"]:
            if finding["module"] != "visual":
                continue
            midpoint = (finding["start_s"] + finding["end_s"]) / 2
            nearest = min(frames, key=lambda item: abs(item - midpoint), default=None)
            if nearest is None:
                continue
            chosen.append((nearest, frames[nearest], finding["title"]))
        if not chosen and frames:
            first = sorted(frames)[0]
            chosen.append((first, frames[first], "fotograma inicial"))
        external = analyze_external(chosen)
        vision_detail = external["detail"]
        model_comment = external.get("comment") or ""
        if external["status"] != "ok":
            observations.append(external["detail"])
    ai_findings = []
    for index, text in enumerate(indicators, start=1):
        ai_findings.append(
            {
                "id": f"ai-hint-{index}",
                "module": "ai",
                "type": "ai_hint",
                "severity": "revisar",
                "start_s": 0,
                "end_s": motion["duration_s"],
                "title": "Indicio visual, no una prueba de origen",
                "reason": text + " La apariencia no permite afirmar que el video sea generado.",
                "recommendation": "Revisa el plano. Si usaste Seedance u otra herramienta, comprueba el etiquetado en la publicación; esta lista no lo da por hecho.",
                "confidence": 0.5,
                "confidence_basis": "0.50 fijo: es un indicio a partir de métricas, no una clasificación de origen.",
                "metric_name": "indicadores",
                "metric_value": len(indicators),
                "metric_formula": "25 puntos por indicador (presentación, zoom, salto de diseño, plano fijo ≥ 3 s), tope 100. La categoría de este módulo no pasa de REVISAR.",
                "metrics": {},
                "evidence": [],
            }
        )
    for index, label in enumerate(claims["ai_label_texts"], start=1):
        ai_findings.append(
            {
                "id": f"ai-label-text-{index}",
                "module": "ai",
                "type": "ai_label_text",
                "severity": "info",
                "start_s": label.get("t") or 0,
                "end_s": label.get("t") or 0,
                "title": "Texto que podría ser una declaración de IA",
                "reason": f"Se leyó: «{label['text']}». Verlo en pantalla no marca como cumplido el etiquetado de la publicación.",
                "recommendation": "Confirma en el menú de publicación de TikTok que la etiqueta corresponde a lo que generaste.",
                "confidence": 0.6,
                "confidence_basis": "Confianza del hallazgo de texto, no del cumplimiento de la norma.",
                "metric_name": "ocr_or_transcript",
                "metric_value": 1,
                "metric_formula": "Coincidencia con expresiones de declaración de IA en el texto extraído.",
                "metrics": {},
                "evidence": [],
            }
        )
    ai = {
        "status": "ok",
        "detail": vision_detail,
        "risk_score": ai_score,
        "formula": "25 puntos por cada indicio visual, tope 100. No estima la probabilidad de que el video sea de IA.",
        "category": ai_category,
        "findings": ai_findings,
        "notes": observations,
        "indicators": indicators,
        "model_comment": model_comment or None,
    }
    audio = {
        "status": "ok",
        "detail": audio_raw["transcript"]["detail"] if audio_raw["has_audio"] else "Sin pista de audio.",
        "findings": audio_raw["findings"],
        "notes": [music_status()["detail"], transcription_status(allow_audio)["detail"]],
        "has_audio": audio_raw["has_audio"],
        "silence": audio_raw["silence"],
        "transcript": {
            "status": audio_raw["transcript"]["status"],
            "detail": audio_raw["transcript"]["detail"],
            "text": audio_raw["transcript"].get("text") or "",
            "segments": audio_raw["transcript"].get("segments") or [],
        },
        "music": audio_raw["music"],
    }
    policies = relate(
        {
            "static_spans": [
                f"{item['start_s']:.2f}–{item['end_s']:.2f}s {item['title']}"
                for item in motion["findings"]
                if item["module"] == "visual" and item["severity"] in {"alto", "revisar"}
            ],
            "audio_notes": ["sin pista de audio"] if not audio_raw["has_audio"] else [],
            "claim_labels": [item["label"] for item in claims["claims"]],
            "ai_notes": indicators,
            "ai_label_notes": [item["text"] for item in claims["ai_label_texts"]],
            "offplatform_notes": [item["text"] for item in contacts] + [item.get("value") or "qr" for item in qr_hits],
            "watermark_notes": [item["platform"] for item in watermark_hits],
            "participation_notes": [motion.get("participation", {}).get("detail") or ""],
        }
    )
    limitations = [
        f"El muestreo visual usa unos {settings['sample_fps']} fotogramas por segundo, no todos los del archivo.",
        "La confianza del detector y el riesgo estimado son cifras distintas.",
        vision_detail,
        transcription_status(allow_audio)["detail"],
        music_status()["detail"],
        "Las fichas de política tienen fecha de consulta. Hay que releerlas antes de publicar.",
        "No se modifica el archivo original.",
        "Dos resultados etiquetados a mano no bastan para calibrar un predictor de sanciones. "
        "El resultado de moderación se anota en este equipo y Marco no consulta a TikTok.",
    ]
    if ocr["status"] != "ok":
        limitations.append(ocr["detail"])
    product = None
    if product_refs:
        tracker.stage("product_scan", 0.0, "Comparando el producto con las fotos de la ficha")
        from app.product_match import compare_product

        def product_progress(sub, detail):
            text = str(detail or "")
            lowered = text.casefold()
            if "juez" in lowered or "claude" in lowered or "gpt" in lowered:
                tracker.stage("judges", sub, text)
            else:
                tracker.stage("product_scan", sub, text)

        from app.lineup_extract import attach_lineup_references

        product_refs, lineup_watches = attach_lineup_references(product_refs, evidence_dir)
        product = compare_product(
            product_refs,
            frames,
            evidence_dir,
            analysis_id,
            motion["duration_s"],
            product_url or "",
            vision_fn=vision_fn,
            reference_origin=reference_origin,
            progress=product_progress,
        )
        if lineup_watches and isinstance(product, dict):
            comparison = product.setdefault("comparison", {})
            descriptions = dict(comparison.get("variant_descriptions") or {})
            for watch in lineup_watches:
                label = str(watch.get("label") or "").strip()
                if label:
                    descriptions[label] = watch
            comparison["variant_descriptions"] = descriptions
            comparison["lineup_watches"] = lineup_watches
        limitations.append(product["detail"])
        policies = relate(
            {
                "static_spans": [
                    f"{item['start_s']:.2f}–{item['end_s']:.2f}s {item['title']}"
                    for item in motion["findings"]
                    if item["module"] == "visual" and item["severity"] in {"alto", "revisar"}
                ],
                "audio_notes": ["sin pista de audio"] if not audio_raw["has_audio"] else [],
                "claim_labels": [item["label"] for item in claims["claims"]],
                "ai_notes": indicators,
                "ai_label_notes": [item["text"] for item in claims["ai_label_texts"]],
                "product_notes": [
                    f"{item['start_s']:.2f}s {item['reason']}" for item in product.get("findings") or []
                ]
                or product.get("notes")
                or [],
                "offplatform_notes": [item["text"] for item in contacts] + [item.get("value") or "qr" for item in qr_hits],
                "watermark_notes": [item["platform"] for item in watermark_hits],
                "participation_notes": [motion.get("participation", {}).get("detail") or ""],
            }
        )
    tracker.stage("report", 0.2, "Cerrando el informe")
    report = build_report(
        video,
        analysis_id,
        motion,
        commercial,
        ai,
        audio,
        policies,
        fragments,
        settings,
        limitations,
        product=product,
    )
    tracker.stage("prompt", 0.05, "Redactando el prompt corregido")
    from app.prompt_correccion import attach_prompt_correction, clip_original_prompt

    report["prompt_entrada"] = clip_original_prompt(generation_prompt)
    updated = attach_prompt_correction(
        report,
        original_prompt=report["prompt_entrada"],
        evidence_dir=evidence_dir,
        product_refs=product_refs,
        call_fn=prompt_fn,
    )
    tracker.stage("prompt", 1.0, "Prompt corregido listo")
    return updated
