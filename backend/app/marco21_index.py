"""Índice experimental 2.1.1-exp: cuatro lecturas A/B/C/D. No sustituye 2.0.0."""

from __future__ import annotations

from app.penalty_cases import EXPERIMENTAL_VERSION
from app.version import DETECTOR_VERSION

# Pesos iniciales documentados como hipótesis (no calibrados en producción).
WEIGHTS_A = {
    "movimiento_real": 18.0,
    "persona_se_mueve": 12.0,
    "producto_se_mueve": 12.0,
    "interaccion_persona_producto": 10.0,
    "sin_slideshow": 12.0,
    "sin_fotos": 10.0,
    "sin_congelados": 12.0,
    "sin_loops": 8.0,
    "dinamica": 6.0,
}


def score_compliance_visual(features: dict) -> dict:
    """A: cumplimiento visual 0–100 (mayor = más evidencia de cumplimiento)."""
    if not features:
        return {"valor": None, "estado": "Datos insuficientes", "detalle": {}}
    points = 0.0
    detail = {}
    checks = [
        ("movimiento_real", features.get("movimiento_real") is True, WEIGHTS_A["movimiento_real"]),
        ("persona_se_mueve", features.get("persona_se_mueve") is True, WEIGHTS_A["persona_se_mueve"]),
        ("producto_se_mueve", features.get("producto_se_mueve") is True, WEIGHTS_A["producto_se_mueve"]),
        (
            "interaccion_persona_producto",
            features.get("interaccion_persona_producto") is True,
            WEIGHTS_A["interaccion_persona_producto"],
        ),
        ("sin_slideshow", features.get("slideshow") is False, WEIGHTS_A["sin_slideshow"]),
        ("sin_fotos", features.get("usa_fotografias") is False, WEIGHTS_A["sin_fotos"]),
        (
            "sin_congelados",
            features.get("congelamientos_prolongados") is False,
            WEIGHTS_A["sin_congelados"],
        ),
        ("sin_loops", features.get("loops") is False, WEIGHTS_A["sin_loops"]),
    ]
    for name, ok, weight in checks:
        gained = weight if ok else 0.0
        # Partial credit when unknown (None) — half weight, labeled.
        if features.get(name.replace("sin_", "") if name.startswith("sin_") else name) is None and name.startswith(
            ("persona", "producto", "interaccion", "movimiento")
        ):
            if name in {"persona_se_mueve", "producto_se_mueve", "interaccion_persona_producto", "movimiento_real"}:
                if features.get(name) is None:
                    gained = weight * 0.35
        points += gained
        detail[name] = {"ok": ok, "puntos": round(gained, 2), "peso": weight}
    prop = features.get("proporcion_dinamica")
    if prop is None:
        dyn = WEIGHTS_A["dinamica"] * 0.35
    else:
        dyn = WEIGHTS_A["dinamica"] * max(0.0, min(1.0, float(prop)))
    points += dyn
    detail["dinamica"] = {"ok": prop, "puntos": round(dyn, 2), "peso": WEIGHTS_A["dinamica"]}
    value = round(min(100.0, points), 2)
    return {
        "valor": value,
        "estado": "ok",
        "pesos": "hipótesis experimental inicial; calibración solo hold-out/LOO",
        "detalle": detail,
    }


def score_technical_risk(motion_summary: dict | None, features: dict | None = None) -> dict:
    """B: riesgo técnico 0–100 (reutiliza pico/heurística 2.0.0 sin retune)."""
    motion_summary = motion_summary or {}
    risk = motion_summary.get("risk_score")
    if risk is None and features:
        risk = features.get("riesgo_tecnico")
    if risk is None:
        return {"valor": None, "estado": "Datos insuficientes", "detalle": {}}
    peak = motion_summary.get("technical_severity_peak")
    if peak is None and features:
        peak = features.get("gravedad_tecnica")
    result = {
        "valor": round(float(risk), 2),
        "estado": "ok",
        "origen": "motor 2.0.0 sin retune",
        "gravedad_tecnica": peak,
    }
    raw = motion_summary.get("gravedad_pixeles_nota")
    if raw is not None and float(raw) != float(result["gravedad_tecnica"] or 0):
        result["nota"] = (
            f"Gravedad de píxeles quietos, solo como nota: {float(raw):.2f}. "
            "No entra al riesgo porque hay movimiento real del presentador."
        )
    return result


def score_analysis_confidence(features: dict | None, mode: str | None = None) -> dict:
    """C: confianza del análisis 0–100."""
    if not features:
        return {"valor": None, "estado": "Datos insuficientes"}
    base = float(features.get("confianza_global") or 0.5)
    if mode and "opencv_proxy" in mode:
        base = min(base, 0.55)
    known = sum(1 for key in ("slideshow", "loops", "fondo_estatico", "usa_fotografias") if features.get(key) is not None)
    coverage = known / 4.0
    value = round(100.0 * (0.6 * base + 0.4 * coverage), 2)
    return {"valor": value, "estado": "ok", "modo": mode, "cobertura_campos": known}


def score_similarity_to_penalized(features: dict, penalized_profiles: list[dict]) -> dict:
    """D: similitud con penalizados 0–100."""
    if not features or not penalized_profiles:
        return {"valor": None, "estado": "Datos insuficientes", "n_referencia": len(penalized_profiles or [])}
    keys = (
        "slideshow",
        "usa_fotografias",
        "congelamientos_prolongados",
        "loops",
        "fondo_estatico",
        "movimiento_real",
        "fotos_pantalla_completa",
        "transiciones_simulan_movimiento",
    )
    scores = []
    for profile in penalized_profiles:
        other = profile.get("features") or profile
        matches = 0
        compared = 0
        for key in keys:
            a = features.get(key)
            b = other.get(key)
            if a is None or b is None:
                continue
            compared += 1
            if bool(a) == bool(b):
                matches += 1
        # quiet duration closeness
        qa = features.get("tramo_quieto_max_s")
        qb = other.get("tramo_quieto_max_s")
        if qa is not None and qb is not None:
            compared += 1
            if abs(float(qa) - float(qb)) <= 0.75:
                matches += 1
        if compared:
            scores.append(matches / compared)
    if not scores:
        return {"valor": None, "estado": "Datos insuficientes", "n_referencia": len(penalized_profiles)}
    value = round(100.0 * (sum(scores) / len(scores)), 2)
    return {
        "valor": value,
        "estado": "ok",
        "n_referencia": len(penalized_profiles),
        "nota": "Similitud de patrón observado; no es probabilidad de sanción TikTok.",
    }


def four_readings(analysis: dict, penalized_profiles: list[dict] | None = None) -> dict:
    features = analysis.get("features") or {}
    a = score_compliance_visual(features)
    b = score_technical_risk(analysis.get("motion_summary"), features)
    c = score_analysis_confidence(features, analysis.get("modo_analisis"))
    d = score_similarity_to_penalized(features, penalized_profiles or [])
    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "A_cumplimiento_visual": a,
        "B_riesgo_tecnico": b,
        "C_confianza_analisis": c,
        "D_similitud_penalizados": d,
        "prohibiciones": [
            "No publica probabilidad de aprobación TikTok.",
            "No fuerza TRUE > FALSE.",
            "No sustituye el detector 2.0.0.",
        ],
    }
