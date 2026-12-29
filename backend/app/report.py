"""Informe. El riesgo estimado y la confianza del detector van separados.

Nunca se usa una categoría de aprobación.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.version import DETECTOR_VERSION

DISCLAIMER = (
    "Este informe estima riesgos con los controles que sí se ejecutaron. "
    "No es una aprobación de TikTok y no certifica que el video cumpla las normas."
)

LABELS = {
    "riesgo_alto": "RIESGO ALTO",
    "revisar": "REVISAR",
    "sin_alertas_importantes": "SIN ALERTAS IMPORTANTES",
}


def label_of(category: str) -> str:
    return LABELS.get(category, category)


def _module(
    module_id: str,
    title: str,
    status: str,
    detail: str,
    score: float | None,
    formula: str,
    category: str | None,
    confidence: float | None,
    confidence_basis: str,
    findings: list,
    notes: list[str],
    extra: dict | None = None,
) -> dict:
    payload = {
        "id": module_id,
        "title": title,
        "status": status,
        "status_detail": detail,
        "risk_score": None if score is None else round(float(score), 2),
        "score_formula": formula,
        "category": category,
        "category_label": label_of(category) if category else None,
        "confidence": confidence,
        "confidence_basis": confidence_basis,
        "findings": findings,
        "notes": notes,
    }
    if extra:
        payload.update(extra)
    return payload


def global_score(modules: dict, settings: dict) -> tuple[float, str, dict, float, float]:
    weights = {
        "visual": float(settings["gw_visual"]),
        "commercial": float(settings["gw_commercial"]),
        "ai": float(settings["gw_ai"]),
        "audio": float(settings["gw_audio"]),
    }
    used = []
    for key, weight in weights.items():
        score = modules[key]["risk_score"]
        if score is None or modules[key]["status"] in {"unavailable", "skipped", "error"}:
            continue
        used.append((key, weight, float(score)))
    total = sum(weight for _key, weight, _score in used)
    if total <= 0:
        peak = float(modules.get("visual", {}).get("technical_severity_peak") or 0)
        return (
            round(peak, 2),
            "No hubo módulos con puntuación. "
            f"La gravedad visual máxima es {peak}. El riesgo global no baja de esa gravedad.",
            {},
            0.0,
            peak,
        )
    components = {}
    score = 0.0
    for key, weight, value in used:
        share = weight / total
        contribution = share * value
        score += contribution
        components[key] = {
            "risk_score": round(value, 2),
            "weight": round(weight, 3),
            "normalized_weight": round(share, 3),
            "contribution": round(contribution, 2),
        }
    formula = (
        "riesgo_global = suma(peso_normalizado × riesgo_del_módulo). "
        "Los pesos se renormalizan entre los módulos que sí devolvieron puntuación. "
        f"Pesos base: visual {weights['visual']}, comercial {weights['commercial']}, "
        f"IA {weights['ai']}, audio {weights['audio']}. "
        "Esta cifra es un promedio. "
        "riesgo_global = max(promedio, gravedad técnica máxima de los hallazgos visuales). "
        "Así un tramo quieto no desaparece al mezclarlo con módulos de puntuación baja. "
        "No es una probabilidad de sanción ni una lectura del sistema de TikTok."
    )
    average = round(score, 2)
    peak = float(modules.get("visual", {}).get("technical_severity_peak") or 0)
    final = round(max(average, peak), 2)
    formula += f" En este informe el promedio es {average} y la gravedad visual máxima es {peak}."
    return final, formula, components, average, peak


def safety_from_risk(risk: float) -> float:
    """Seguridad estimada: 100 menos el riesgo global. No es una aprobación."""
    return round(100.0 - float(risk), 2)


def safety_band(risk: float) -> str:
    """Verde si seguridad >= 80, ámbar si 50 <= seguridad < 80, rojo si seguridad < 50."""
    safety = 100.0 - float(risk)
    if safety >= 80:
        return "bajo"
    if safety >= 50:
        return "revisar"
    return "alto"


def safety_label(risk: float) -> str:
    return {"bajo": "Bajo riesgo", "revisar": "Revisar", "alto": "Riesgo alto"}[safety_band(risk)]


def global_category(modules: dict, score: float) -> str:
    """El veredicto del informe sigue la seguridad, no la categoría cruda de un módulo.

    Verde (sin alertas importantes) si seguridad >= 80, revisar si 50 <= seguridad < 80,
    riesgo alto si seguridad < 50. Así un cierre quieto que ya no entra al riesgo
    no deja el informe en «Revisar» cuando la seguridad es 83.99.
    """
    _ = modules
    band = safety_band(score)
    if band == "bajo":
        return "sin_alertas_importantes"
    if band == "revisar":
        return "revisar"
    return "riesgo_alto"


def _summary(category: str, findings: list[dict], motion: dict) -> str:
    important = [
        item
        for item in findings
        if item["severity"] in {"alto", "revisar"} and item.get("cuenta_en_riesgo", True)
    ]
    if category == "sin_alertas_importantes" or not important:
        return (
            f"En {motion['duration_s']:.1f} s no hubo alertas importantes en los controles ejecutados. "
            "Eso no significa que TikTok vaya a aceptar el video."
        )
    lead = important[0]
    return (
        f"Hay {len(important)} hallazgos para revisar antes de publicar. "
        f"El primero es «{lead['title']}» de {lead['start_s']:.1f} s a {lead['end_s']:.1f} s. "
        f"El tramo de baja variación más largo mide {motion['longest_low_variation_s']:.1f} s. "
        "Corrige y vuelve a analizar. Este informe no aprueba el video."
    )


def _checklist(modules: dict, ocr_status: str) -> list[dict]:
    visual = modules["visual"]
    items = [
        {
            "id": "estaticos",
            "text": "Revisar cada tramo quieto de más de un segundo y sustituirlo por movimiento de muñeca, reloj o cámara.",
            "state": "pendiente" if any(
                item["severity"] in {"alto", "revisar"} and item.get("cuenta_en_riesgo", True)
                for item in visual["findings"]
            ) else "sin_hallazgos",
        },
        {
            "id": "cortes",
            "text": "Confirmar que los cambios de plano no se estén usando como si fueran movimiento real.",
            "state": "pendiente" if any(item["type"] == "slideshow" for item in visual["findings"]) else "sin_hallazgos",
        },
        {
            "id": "texto",
            "text": "Verificar precios, garantía, materiales y resistencia al agua con la ficha del producto.",
            "state": "pendiente" if modules["commercial"]["findings"] else ("no_ejecutado" if ocr_status != "ok" else "sin_hallazgos"),
        },
        {
            "id": "ia",
            "text": "Comprobar en la publicación el etiquetado de contenido generado o editado de forma significativa. Una palabra en pantalla no cierra este punto.",
            "state": "manual",
        },
        {
            "id": "politica",
            "text": "Volver a abrir la Content Policy de TikTok Shop México el día de la publicación.",
            "state": "manual",
        },
        {
            "id": "audio",
            "text": "Escuchar el audio y decidir si hace falta narración. La ausencia de voz no se marca sola como infracción.",
            "state": "manual" if any(item["type"] == "no_audio" for item in modules["audio"]["findings"]) else "sin_hallazgos",
        },
        {
            "id": "reanalisis",
            "text": "Subir la versión corregida y comparar el informe. No se modifica el archivo original.",
            "state": "manual",
        },
    ]
    return items


def _review_loop(observation: dict) -> dict:
    start = float(observation["start_s"])
    end = float(observation["end_s"])
    return {
        "id": "loop-revision",
        "module": "visual",
        "type": "loop_revision",
        "severity": "revisar",
        "cuenta_en_riesgo": False,
        "start_s": round(start, 3),
        "end_s": round(end, 3),
        "title": "Bucle para revisar",
        "reason": (
            f"Se midió un bucle de {start:.3f} s a {end:.3f} s "
            f"({float(observation['duration_s']):.3f} s, periodo {float(observation['period_s']):.3f} s). "
            "Conviene revisar ese intervalo. Esta medición no afirma que el bucle infrinja las políticas de TikTok."
        ),
        "recommendation": (
            "Mira el intervalo y decide si ese plano debe cambiar. "
            "El detector no lo trata como una infracción y no modifica el riesgo calculado."
        ),
        "confidence": 1,
        "confidence_basis": "El intervalo sale de la medición del bucle. No es una probabilidad de sanción.",
        "metric_name": "duracion_bucle_s",
        "metric_value": round(float(observation["duration_s"]), 3),
        "metric_formula": "Fin del bucle menos inicio. No entra en la fórmula de riesgo si dura menos que min_finding_s.",
        "metrics": {"period_s": round(float(observation["period_s"]), 3)},
        "technical_severity": 0,
        "technical_severity_basis": "No entra en la gravedad técnica ni en el riesgo. Es una revisión, no una sanción.",
        "evidence": [],
    }


def comprobaciones_pendientes(modules: dict, checklist: list[dict] | None = None) -> list[dict]:
    """Verificaciones que no se ejecutaron o que una persona tiene que revisar."""
    items = []
    transcript = (modules.get("audio") or {}).get("transcript") or {}
    if transcript.get("status") in {"unavailable", "error", "skipped"}:
        detail = transcript.get("detail") or "La transcripción de audio no está disponible."
        items.append({"id": "transcripcion", "estado": "no_ejecutada", "texto": detail})
    loop = (modules.get("visual") or {}).get("loop_observation")
    if loop:
        items.append({
            "id": "bucle",
            "estado": "revision_humana",
            "texto": (
                f"Hay un bucle de {float(loop['start_s']):.3f} s a {float(loop['end_s']):.3f} s. "
                "Hay que revisarlo. No afirma una infracción de TikTok."
            ),
        })
    for finding in (modules.get("commercial") or {}).get("findings") or []:
        blob = f"{finding.get('reason', '')} {finding.get('recommendation', '')}".lower()
        if "water resistant" in blob:
            items.append({
                "id": "ocr_agua",
                "estado": "revision_humana",
                "texto": (
                    "El OCR encontró un texto parecido a «water resistant». "
                    "Contrástalo con las especificaciones reales del producto. "
                    "No queda declarado verdadero, falso ni infractor."
                ),
            })
            break
    seen = {item["id"] for item in items}
    for check in checklist or []:
        if check.get("state") in {"pendiente", "no_ejecutado", "manual"} and check.get("id") not in seen:
            items.append({"id": check["id"], "estado": check["state"], "texto": check["text"]})
    return items


def _visual_formula(motion: dict, visual_risk: float, part: dict) -> str:
    """La frase final del módulo visual usa el riesgo que sí entra al global."""
    base = motion.get("score_formula") or ""
    marker = " En este video la suma de componentes es "
    head = base.split(marker)[0] if marker in base else base
    component = float(motion.get("component_sum") or 0)
    raw_peak = float(motion.get("technical_severity_peak") or 0)
    still = float(part.get("still_frame_risk") or 0)
    if part.get("discount_static_peak"):
        return (
            head
            + f" En este video la suma de componentes es {component:.2f}. "
            + f"La gravedad de píxeles quietos es {raw_peak:.2f} y queda como nota: "
            + "no entra al riesgo porque el presentador se mueve dentro del plano. "
            + f"El riesgo visual mostrado es {visual_risk:.2f}."
        )
    if still > 0 and visual_risk > max(component, raw_peak) + 0.01:
        return (
            head
            + f" En este video la suma de componentes es {component:.2f} "
            + f"y la gravedad del tramo de píxeles es {raw_peak:.2f}. "
            + "Sin movimiento real del presentador, el piso de fotograma fijo deja "
            + f"el riesgo visual mostrado en {visual_risk:.2f}."
        )
    return base


def build_report(
    video: dict,
    analysis_id: str,
    motion: dict,
    commercial: dict,
    ai: dict,
    audio: dict,
    policies: list,
    ocr_fragments: list,
    settings: dict,
    limitations: list[str],
    product: dict | None = None,
) -> dict:
    from app.participation import adjusted_visual_scores

    visual_risk, visual_peak, participation_note = adjusted_visual_scores(motion)
    part = motion.get("participation") or {}
    visual_formula = _visual_formula(motion, visual_risk, part)
    visual_category = motion["category"]
    if part.get("discount_static_peak"):
        still_drives = any(
            item.get("module") == "visual"
            and item.get("severity") in {"alto", "revisar"}
            and item.get("cuenta_en_riesgo", True)
            for item in motion.get("findings") or []
        )
        if not still_drives:
            visual_category = "sin_alertas_importantes"
    visual_notes = [
        f"Movimiento interno: {motion['real_motion_s']:.2f} s. Cortes: {motion['cut_count']} ({motion['cut_s']:.2f} s).",
        "Un cambio de plano no se suma como movimiento del producto.",
        (
            f"Planos: {motion.get('shot_count', 0)}. Transiciones: {motion.get('transition_count', motion['cut_count'])}. "
            f"Proporción de baja variación: {motion.get('static_ratio', 0):.0%}. "
            f"Intervalos congelados, entre los que no son corte: {motion.get('repeated_frame_ratio', 0):.0%}."
        ),
        (
            f"Suma de componentes: {motion.get('component_sum', motion['risk_score'])}. "
            f"Gravedad técnica de píxeles quietos: {motion.get('technical_severity_peak', 0)}. "
            f"Gravedad que entra al riesgo global: {visual_peak}. "
            "La gravedad técnica no es una probabilidad de sanción. "
            "Es distinta del riesgo visual, del riesgo global y de la confianza del detector."
        ),
    ]
    if participation_note:
        visual_notes.append(participation_note)
    if part.get("detail"):
        visual_notes.append(part["detail"])
    visual = _module(
        "visual",
        "Riesgo visual",
        "ok",
        "Medición local de fotogramas con OpenCV.",
        visual_risk,
        visual_formula,
        visual_category,
        motion["confidence"],
        motion["confidence_formula"],
        [item for item in motion["findings"] if item["module"] == "visual"],
        visual_notes,
        {
            "segments": motion["segments"],
            "real_motion_s": motion["real_motion_s"],
            "low_variation_s": motion["low_variation_s"],
            "longest_low_variation_s": motion["longest_low_variation_s"],
            "slideshow": motion["slideshow"],
            "interval_counts": motion["interval_counts"],
            "shots": motion.get("shots") or [],
            "shot_count": motion.get("shot_count"),
            "transition_count": motion.get("transition_count"),
            "repeated_frame_ratio": motion.get("repeated_frame_ratio"),
            "static_ratio": motion.get("static_ratio"),
            "technical_severity_peak": visual_peak,
            "technical_severity_peak_raw": motion.get("technical_severity_peak"),
            "component_sum": motion.get("component_sum"),
            "components": motion.get("components"),
            "loop_observation": motion.get("loop_observation"),
            "participation": part or None,
        },
    )
    observation = motion.get("loop_observation")
    if observation and not observation.get("entra_en_hallazgo"):
        visual["findings"].append(_review_loop(observation))
    commercial_module = _module(
        "commercial",
        "Riesgo de contenido comercial",
        commercial["status"],
        commercial["detail"],
        commercial["risk_score"],
        commercial["formula"],
        commercial["category"],
        None,
        "La confianza de cada frase es la del OCR o de la transcripción, no una probabilidad de que sea falsa.",
        commercial["findings"],
        commercial["notes"],
    )
    ai_module = _module(
        "ai",
        "Riesgo relacionado con contenido generado por IA",
        ai["status"],
        ai["detail"],
        ai["risk_score"],
        ai["formula"],
        ai["category"],
        None,
        "Los indicios no estiman la probabilidad de que el video sea sintético.",
        ai["findings"],
        ai["notes"],
        {"model_comment": ai.get("model_comment"), "indicators": ai.get("indicators", [])},
    )
    audio_score = 0.0 if audio["status"] == "ok" else None
    audio_module = _module(
        "audio",
        "Riesgo de audio y texto en pantalla",
        audio["status"],
        audio["detail"],
        audio_score,
        "El audio no suma riesgo por sí solo. Un video sin voz queda en información, no en riesgo alto.",
        "sin_alertas_importantes",
        None,
        "",
        audio["findings"],
        audio["notes"],
        {
            "has_audio": audio["has_audio"],
            "silence": audio.get("silence"),
            "transcript": audio.get("transcript"),
            "music": audio.get("music"),
            "ocr_fragments": ocr_fragments,
        },
    )
    modules = {
        "visual": visual,
        "commercial": commercial_module,
        "ai": ai_module,
        "audio": audio_module,
    }
    if product is not None:
        modules["product"] = _module(
            "product",
            "Coincidencia con el producto",
            product["status"],
            product["detail"],
            product.get("risk_score"),
            product.get("formula") or "Sin fotos de referencia no hay puntuación de coincidencia.",
            product.get("category"),
            None,
            "La comparación automática usa visión solo si hay OPENAI_API_KEY. No es una probabilidad de sanción.",
            product.get("findings") or [],
            product.get("notes") or [],
            {"comparison": product.get("comparison"), "product_url": (product.get("comparison") or {}).get("product_url")},
        )
    score, formula, components, average, peak = global_score(modules, settings)
    if participation_note:
        formula += " " + participation_note + "No es una probabilidad de sanción ni una lectura del sistema de TikTok."
    product_risk = None if product is None else product.get("risk_score")
    if product_risk is not None and float(product_risk) > score:
        score = round(float(product_risk), 2)
        formula += (
            f" El módulo de coincidencia con el producto fija un piso de {score:.2f}. "
            "Un desajuste de diseño no puede quedar tapado por un riesgo visual bajo."
        )
    category = global_category(modules, score)
    findings = []
    for module in modules.values():
        findings.extend(module["findings"])
    findings.sort(key=lambda item: (item["start_s"], item["end_s"], item["id"]))
    checklist = _checklist(modules, commercial["ocr_status"])
    if product is not None:
        if product.get("status") == "ok":
            # La comparación con fotos y visión ya se ejecutó. El hallazgo, si hay,
            # queda en Problemas encontrados; esta casilla no sigue pendiente.
            state = "hecho"
        else:
            state = "no_ejecutado"
        checklist.insert(
            0,
            {
                "id": "producto",
                "text": "Comparar el producto del video con las fotos de la ficha, incluido el diseño visible.",
                "state": state,
            },
        )
    report = {
        "analysis_id": analysis_id,
        "video_id": video["id"],
        "filename": video["filename"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": DISCLAIMER,
        "category": category,
        "category_label": safety_label(score),
        "detector_version": DETECTOR_VERSION,
        "global_risk_score": score,
        "safety_score": safety_from_risk(score),
        "safety_band": safety_band(score),
        "safety_label": safety_label(score),
        "global_average": average,
        "visual_severity_peak": peak,
        "global_formula": formula,
        "global_components": components,
        "detector_confidence": motion["confidence"],
        "confidence_formula": motion["confidence_formula"],
        "summary": _summary(category, findings, motion),
        "metadata": {
            "duration_s": video["duration_s"],
            "width": video["width"],
            "height": video["height"],
            "fps": video["fps"],
            "aspect": video["aspect"],
            "has_audio": bool(video["has_audio"]),
            "video_codec": video["video_codec"],
            "audio_codec": video["audio_codec"],
            "size_bytes": video["size_bytes"],
        },
        "modules": modules,
        "findings": findings,
        "checklist": checklist,
        "comprobaciones_pendientes": comprobaciones_pendientes(modules, checklist),
        "policies": policies,
        "limitations": limitations,
        "parent_video_id": video.get("parent_id"),
    }
    return _with_prompt(report)


def _with_prompt(report: dict) -> dict:
    from app.prompt_mejora import attach_prompt

    return attach_prompt(report)


def to_markdown(report: dict) -> str:
    risk = float(report.get("global_risk_score") or 0)
    safety = safety_from_risk(risk)
    lines = [
        f"# Informe {report['analysis_id']}",
        "",
        f"Archivo: {report['filename']}",
        "",
        "## Seguridad estimada",
        "",
        f"**{safety:.2f}**",
        "",
        safety_label(risk),
        "",
        f"> {report['disclaimer']}",
        "",
        f"**Categoría:** {safety_label(risk)}",
        f"**Resultado de moderación:** {report.get('moderation_outcome') or 'no forma parte de este cálculo'}",
        f"**Riesgo visual:** {report.get('modules', {}).get('visual', {}).get('risk_score', '—')}",
        f"**Gravedad técnica máxima:** {report.get('visual_severity_peak', '—')}. No es una probabilidad de sanción.",
        f"**Riesgo global estimado:** {report.get('global_risk_score', '—')}",
        f"**Confianza de la medición:** {report.get('detector_confidence', '—')}",
        f"**Versión del detector:** {report.get('detector_version', 'anterior')}",
        "",
        "## Comprobaciones pendientes",
        "",
    ]
    pending = report.get("comprobaciones_pendientes")
    if pending is None:
        pending = comprobaciones_pendientes(report.get("modules") or {}, report.get("checklist"))
    if pending:
        for item in pending:
            lines.append(f"- {item['estado']}: {item['texto']}")
    else:
        lines.append("No hay comprobaciones pendientes en los controles ejecutados.")
    lines += [
        "",
        report["global_formula"],
        "",
        "## 1. Resumen",
        "",
        report["summary"],
        "",
    ]
    section_ids = ["visual", "commercial"]
    if (report.get("modules") or {}).get("product"):
        section_ids.append("product")
    section_ids.extend(["ai", "audio"])
    for section, module in enumerate(section_ids, start=2):
        block = (report.get("modules") or {}).get(module)
        if not block:
            continue
        lines += [
            f"## {section}. {block['title']}",
            "",
            f"Estado: {block['status']}. {block['status_detail']}",
            f"Riesgo del módulo: {block['risk_score'] if block['risk_score'] is not None else 'no calculado'}",
            f"Fórmula: {block['score_formula']}",
            "",
        ]
        if not block["findings"]:
            lines.append("Sin hallazgos en este módulo.")
            lines.append("")
        for finding in block["findings"]:
            lines += [
                f"### {finding['title']} ({finding['start_s']:.2f}–{finding['end_s']:.2f} s)",
                "",
                finding["reason"],
                "",
                f"Métrica {finding['metric_name']} = {finding['metric_value']}. {finding['metric_formula']}",
                f"Gravedad técnica: {finding.get('technical_severity', '—')}. {finding.get('technical_severity_basis', '')}",
                f"Confianza del detector en este hallazgo: {finding['confidence']}. {finding['confidence_basis']}",
                f"Recomendación: {finding['recommendation']}",
                "",
            ]
    lines += ["## 7. Línea de tiempo", ""]
    for finding in report["findings"]:
        lines.append(f"- {finding['start_s']:.2f}–{finding['end_s']:.2f} s · {finding['severity']} · {finding['title']}")
    lines += ["", "## 10. Lista de verificación", ""]
    for item in report["checklist"]:
        lines.append(f"- [{item['state']}] {item['text']}")
    lines += ["", "## Limitaciones", ""]
    for item in report["limitations"]:
        lines.append(f"- {item}")
    original = (report.get("prompt_entrada") or "").strip()
    if original:
        lines += ["", "## Prompt con el que se generó el video", "", original, ""]
    prompt = report.get("prompt_mejora")
    if prompt:
        lines += ["", "## Prompt para rehacer el video", "", prompt.rstrip(), ""]
    correction = report.get("prompt_correccion") or {}
    if correction:
        lines += ["", "## Análisis del prompt y prompt corregido", ""]
        if correction.get("notice"):
            lines += [str(correction["notice"]), ""]
        if correction.get("analisis"):
            lines += ["### Análisis", "", str(correction["analisis"]), ""]
        corrected = str(correction.get("prompt_corregido") or "").rstrip()
        if corrected:
            lines += ["### Prompt corregido", "", corrected, ""]
        changes = correction.get("cambios") or []
        if changes:
            lines += ["### Cambios vs. tu prompt", ""]
            for item in changes:
                lines.append(f"- {item}")
            lines.append("")
    lines.append("")
    return "\n".join(lines)


def compare_reports(before: dict, after: dict) -> dict:
    def types(report: dict) -> set[str]:
        return {item["type"] for item in report["findings"] if item["severity"] in {"alto", "revisar"}}

    previous = types(before)
    current = types(after)
    return {
        "before": {
            "analysis_id": before["analysis_id"],
            "filename": before["filename"],
            "category": before["category"],
            "category_label": before["category_label"],
            "global_risk_score": before["global_risk_score"],
        },
        "after": {
            "analysis_id": after["analysis_id"],
            "filename": after["filename"],
            "category": after["category"],
            "category_label": after["category_label"],
            "global_risk_score": after["global_risk_score"],
        },
        "delta_risk": round(after["global_risk_score"] - before["global_risk_score"], 2),
        "resolved_types": sorted(previous - current),
        "remaining_types": sorted(previous & current),
        "new_types": sorted(current - previous),
    }
