"""Fases C y D: comparación e hipótesis explicables (Marco 2.1)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from app.dataset_eval import EVAL_DIR
from app.marco21_analysis import FEATURE_BOOLS, FP_CANDIDATE
from app.marco21_index import four_readings
from app.penalty_cases import EXPERIMENTAL_VERSION

COMPARE_FEATURES = FEATURE_BOOLS


def _load_json(name: str) -> dict:
    path = EVAL_DIR / name
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _analyses_from_phase(payload: dict, group: str) -> list[dict]:
    rows = []
    for item in payload.get("resultados") or []:
        analysis = item.get("analisis")
        if not analysis:
            continue
        rows.append(
            {
                "id": analysis.get("case_id") or item.get("id_tiktok") or item.get("archivo"),
                "archivo": analysis.get("archivo"),
                "group": group,
                "features": analysis.get("features") or {},
                "motion_summary": analysis.get("motion_summary") or {},
                "modo_analisis": analysis.get("modo_analisis"),
                "analysis": analysis,
            }
        )
    return rows


def _rate(rows: list[dict], key: str) -> dict:
    values = [row["features"].get(key) for row in rows]
    known = [value for value in values if value is not None]
    if not known:
        return {"n": 0, "tasa": None, "media_bool": None}
    truths = sum(1 for value in known if bool(value))
    return {"n": len(known), "tasa": round(truths / len(known), 4), "positivos": truths}


def _mean(rows: list[dict], key: str) -> dict:
    values = []
    for row in rows:
        value = row["features"].get(key)
        if value is None:
            value = (row.get("motion_summary") or {}).get(key)
        if value is None:
            continue
        try:
            values.append(float(value))
        except (TypeError, ValueError):
            continue
    if not values:
        return {"n": 0, "media": None}
    return {"n": len(values), "media": round(sum(values) / len(values), 4)}


def build_comparison() -> dict:
    penalized_payload = _load_json("marco21_hallazgos_penalizados.json")
    approved_payload = _load_json("marco21_hallazgos_aprobados.json")
    penalized = _analyses_from_phase(penalized_payload, "penalizado_afirmado")
    approved = _analyses_from_phase(approved_payload, "aprobado_afirmado")
    columns = {}
    for key in COMPARE_FEATURES:
        columns[key] = {
            "penalizados_disponibles": _rate(penalized, key),
            "aprobados": _rate(approved, key),
        }
    continuous = {
        "duracion_dinamica_s": {
            "penalizados_disponibles": _mean(penalized, "duracion_dinamica_s"),
            "aprobados": _mean(approved, "duracion_dinamica_s"),
        },
        "proporcion_dinamica": {
            "penalizados_disponibles": _mean(penalized, "proporcion_dinamica"),
            "aprobados": _mean(approved, "proporcion_dinamica"),
        },
        "tramo_quieto_max_s": {
            "penalizados_disponibles": _mean(penalized, "tramo_quieto_max_s"),
            "aprobados": _mean(approved, "tramo_quieto_max_s"),
        },
        "riesgo_tecnico": {
            "penalizados_disponibles": _mean(penalized, "riesgo_tecnico"),
            "aprobados": _mean(approved, "riesgo_tecnico"),
        },
    }
    common_pen = _features_majority(penalized, True)
    common_apr = _features_majority(approved, True)
    shared = sorted(set(common_pen) & set(common_apr))
    only_pen = sorted(set(common_pen) - set(common_apr))
    only_apr = sorted(set(common_apr) - set(common_pen))
    contradictions = _contradictions(penalized, approved)
    fp_case = None
    for row in approved:
        if row["archivo"] == FP_CANDIDATE:
            fp_case = {
                "archivo": row["archivo"],
                "features": row["features"],
                "motion_summary": row["motion_summary"],
                "vs_penalizados": {
                    key: {
                        "caso": row["features"].get(key),
                        "tasa_penalizados": (columns.get(key) or {})
                        .get("penalizados_disponibles", {})
                        .get("tasa"),
                    }
                    for key in (
                        "slideshow",
                        "congelamientos_prolongados",
                        "loops",
                        "fondo_estatico",
                        "usa_fotografias",
                    )
                },
            }
            break
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "n_penalizados_analizados": len(penalized),
        "n_aprobados_analizados": len(approved),
        "tasas_booleanas": columns,
        "medias": continuous,
        "comunes_penalizados": common_pen,
        "comunes_aprobados": common_apr,
        "compartidas": shared,
        "solo_penalizados": only_pen,
        "solo_aprobados": only_apr,
        "contradicciones": contradictions,
        "caso_87a922": fp_case,
        "nota": (
            "Comparación descriptiva. Sin causalidad automática. "
            "Etiquetas afirmadas por el usuario; no son dictamen TikTok."
        ),
        "fp_fn_respecto_etiqueta_afirmada": _fp_fn_note(penalized, approved),
    }
    return payload


def _features_majority(rows: list[dict], truth: bool, min_rate: float = 0.6) -> list[str]:
    names = []
    for key in COMPARE_FEATURES:
        rate = _rate(rows, key)
        if rate["tasa"] is None or rate["n"] < 1:
            continue
        if truth and rate["tasa"] >= min_rate:
            names.append(key)
        if not truth and rate["tasa"] <= (1 - min_rate):
            names.append(key)
    return names


def _contradictions(penalized: list[dict], approved: list[dict]) -> list[dict]:
    out = []
    for row in approved:
        feats = row["features"]
        if feats.get("slideshow") or feats.get("congelamientos_prolongados"):
            out.append(
                {
                    "id": row["id"],
                    "archivo": row["archivo"],
                    "grupo_afirmado": "aprobado_afirmado",
                    "patron": "slideshow o congelados presentes en afirmado-aprobado",
                    "features": {
                        "slideshow": feats.get("slideshow"),
                        "congelamientos_prolongados": feats.get("congelamientos_prolongados"),
                        "tramo_quieto_max_s": feats.get("tramo_quieto_max_s"),
                    },
                }
            )
    for row in penalized:
        feats = row["features"]
        if feats.get("movimiento_real") and not feats.get("slideshow") and not feats.get("congelamientos_prolongados"):
            out.append(
                {
                    "id": row["id"],
                    "archivo": row["archivo"],
                    "grupo_afirmado": "penalizado_afirmado",
                    "patron": "movimiento real sin slideshow/congelados en afirmado-penalizado",
                    "features": {
                        "movimiento_real": feats.get("movimiento_real"),
                        "slideshow": feats.get("slideshow"),
                        "congelamientos_prolongados": feats.get("congelamientos_prolongados"),
                    },
                }
            )
    return out


def _fp_fn_note(penalized: list[dict], approved: list[dict]) -> dict:
    """Respecto a etiqueta afirmada, usando heurística experimental (no oficial)."""
    def flagged(features: dict) -> bool:
        return bool(
            features.get("slideshow")
            or features.get("congelamientos_prolongados")
            or features.get("fotos_pantalla_completa")
            or (float(features.get("tramo_quieto_max_s") or 0) >= 1.2 and features.get("fondo_estatico"))
        )

    tp = sum(1 for row in penalized if flagged(row["features"]))
    fn = sum(1 for row in penalized if not flagged(row["features"]))
    fp = sum(1 for row in approved if flagged(row["features"]))
    tn = sum(1 for row in approved if not flagged(row["features"]))
    return {
        "definicion_positiva": "slideshow|congelados|fotos_pantalla_completa|(quieto>=1.2 y fondo_estatico)",
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "nota": "Respecto a etiqueta afirmada del usuario, no a un ground truth oficial de TikTok.",
    }


def render_comparison_md(payload: dict) -> str:
    lines = [
        "# Comparación Marco 2.1 — penalizados disponibles vs aprobados",
        "",
        payload["nota"],
        "",
        f"n penalizados analizados: {payload['n_penalizados_analizados']}. "
        f"n aprobados: {payload['n_aprobados_analizados']}.",
        "",
        "## Tasas booleanas",
        "",
        "| Característica | Tasa penalizados | n | Tasa aprobados | n |",
        "|---|---:|---:|---:|---:|",
    ]
    for key, item in payload["tasas_booleanas"].items():
        p = item["penalizados_disponibles"]
        a = item["aprobados"]
        lines.append(
            f"| {key} | {p.get('tasa')} | {p.get('n')} | {a.get('tasa')} | {a.get('n')} |"
        )
    lines.extend(["", "## Medias", "", "| Métrica | Media penalizados | Media aprobados |", "|---|---:|---:|"])
    for key, item in payload["medias"].items():
        lines.append(
            f"| {key} | {item['penalizados_disponibles'].get('media')} | {item['aprobados'].get('media')} |"
        )
    lines.extend(
        [
            "",
            "## Patrones",
            "",
            f"- Comunes penalizados: {', '.join(payload['comunes_penalizados']) or '—'}",
            f"- Comunes aprobados: {', '.join(payload['comunes_aprobados']) or '—'}",
            f"- Compartidas: {', '.join(payload['compartidas']) or '—'}",
            f"- Solo penalizados: {', '.join(payload['solo_penalizados']) or '—'}",
            f"- Solo aprobados: {', '.join(payload['solo_aprobados']) or '—'}",
            "",
            "## Caso 87a922 (FP candidato 2.0.0)",
            "",
        ]
    )
    fp = payload.get("caso_87a922")
    if not fp:
        lines.append("No encontrado.")
    else:
        lines.append(f"Archivo `{fp['archivo']}`. Riesgo técnico: {(fp.get('motion_summary') or {}).get('risk_score')}.")
        lines.append(f"Tramo quieto: {(fp.get('features') or {}).get('tramo_quieto_max_s')} s.")
        lines.append("")
        lines.append("| Señal | Caso | Tasa penalizados |")
        lines.append("|---|---|---:|")
        for key, item in (fp.get("vs_penalizados") or {}).items():
            lines.append(f"| {key} | {item.get('caso')} | {item.get('tasa_penalizados')} |")
    lines.extend(["", "## FP/FN (etiqueta afirmada)", "", json.dumps(payload["fp_fn_respecto_etiqueta_afirmada"], ensure_ascii=False), ""])
    return "\n".join(lines)


def write_comparison_csv(payload: dict, path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "caracteristica",
                "tasa_penalizados",
                "n_penalizados",
                "tasa_aprobados",
                "n_aprobados",
            ]
        )
        for key, item in payload["tasas_booleanas"].items():
            p = item["penalizados_disponibles"]
            a = item["aprobados"]
            writer.writerow([key, p.get("tasa"), p.get("n"), a.get("tasa"), a.get("n")])


def build_hypotheses(comparison: dict | None = None) -> dict:
    comparison = comparison or build_comparison()
    hypotheses = []
    only_pen = comparison.get("solo_penalizados") or []
    shared = comparison.get("compartidas") or []
    rates = comparison.get("tasas_booleanas") or {}

    def rate_gap(key: str) -> float | None:
        p = (rates.get(key) or {}).get("penalizados_disponibles", {}).get("tasa")
        a = (rates.get(key) or {}).get("aprobados", {}).get("tasa")
        if p is None or a is None:
            return None
        return round(p - a, 4)

    for key in ("slideshow", "congelamientos_prolongados", "usa_fotografias", "fondo_estatico", "loops"):
        gap = rate_gap(key)
        n_p = (rates.get(key) or {}).get("penalizados_disponibles", {}).get("n") or 0
        n_a = (rates.get(key) or {}).get("aprobados", {}).get("n") or 0
        if gap is None:
            label = "evidencia insuficiente"
            text = f"No hay tasa comparable para {key}."
        elif n_p < 3 or n_a < 5:
            label = "evidencia insuficiente"
            text = f"n pequeño (pen={n_p}, apr={n_a}) para {key}; gap={gap}."
        elif gap >= 0.25:
            label = "patrón observado"
            text = (
                f"La tasa de `{key}` es mayor en penalizados afirmados (gap={gap}). "
                "No implica causalidad ni regla oficial de TikTok MX."
            )
        elif abs(gap) < 0.1:
            label = "hipótesis experimental"
            text = f"`{key}` aparece en tasas similares (gap={gap}); poca separación en este n."
        else:
            label = "hipótesis experimental"
            text = f"Separación moderada en `{key}` (gap={gap})."
        hypotheses.append(
            {
                "id": f"h_{key}",
                "titulo": f"Señal `{key}`",
                "texto": text,
                "etiqueta": label,
                "n_penalizados": n_p,
                "n_aprobados": n_a,
                "gap": gap,
                "confianza": "baja" if (n_p < 5 or n_a < 8) else "media",
                "limitaciones": [
                    "Dataset pequeño",
                    "Etiquetas afirmadas por usuario",
                    "Proxy OpenCV posible si no hubo API",
                ],
                "a_favor": only_pen if key in only_pen else [],
                "en_contra": shared if key in shared else [],
            }
        )

    hypotheses.append(
        {
            "id": "h_brief_still_frame",
            "titulo": "Brief Still Frame Content",
            "texto": (
                "El brief del usuario describe presentador/producto en imágenes fijas, "
                "fotos a pantalla completa y fondos que no cambian. Eso alimenta la etiqueta "
                "'regla oficial documentada' solo como descripción del aviso recibido; "
                "umbrales numéricos del informe ausente quedan como hipótesis."
            ),
            "etiqueta": "regla oficial documentada",
            "n_penalizados": comparison.get("n_penalizados_analizados"),
            "n_aprobados": comparison.get("n_aprobados_analizados"),
            "confianza": "media",
            "limitaciones": ["Informe técnico de referencia no está en el árbol del proyecto"],
            "a_favor": comparison.get("caso_87a922") and [] or [],
            "en_contra": [],
        }
    )

    fp = comparison.get("caso_87a922")
    hypotheses.append(
        {
            "id": "h_87a922_fp",
            "titulo": "Falso positivo candidato 87a922",
            "texto": (
                "El motor 2.0.0 marca riesgo técnico elevado (~46.95) con tramo quieto ~1.878 s "
                "en un video afirmado como aprobado. Útil para no forzar TRUE>FALSE y para "
                "separar lectura técnica (B) de similitud con penalizados (D)."
            ),
            "etiqueta": "hipótesis experimental",
            "caso": fp,
            "confianza": "media",
            "limitaciones": ["Un solo caso", "Sin dictamen TikTok verificable en repo"],
        }
    )

    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "hipotesis": hypotheses,
        "nota": "Cada hipótesis está etiquetada. Sin causalidad automática.",
    }


def write_phases_cd() -> dict:
    comparison = build_comparison()
    (EVAL_DIR / "marco21_comparacion.json").write_text(
        json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_comparacion.md").write_text(render_comparison_md(comparison), encoding="utf-8")
    write_comparison_csv(comparison, EVAL_DIR / "marco21_comparacion.csv")
    hypotheses = build_hypotheses(comparison)
    (EVAL_DIR / "marco21_hipotesis.json").write_text(
        json.dumps(hypotheses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_hipotesis.md").write_text(_render_hypotheses_md(hypotheses), encoding="utf-8")
    return {"comparacion": comparison, "hipotesis": hypotheses}


def _render_hypotheses_md(payload: dict) -> str:
    lines = ["# Hipótesis Marco 2.1", "", payload["nota"], ""]
    for item in payload["hipotesis"]:
        lines.extend(
            [
                f"## {item['titulo']}",
                "",
                f"Etiqueta: **{item['etiqueta']}**. Confianza: {item.get('confianza')}.",
                "",
                item["texto"],
                "",
                f"Limitaciones: {', '.join(item.get('limitaciones') or [])}",
                "",
            ]
        )
    return "\n".join(lines)


def write_indices() -> dict:
    """Fase E: calcula A/B/C/D para cada análisis guardado."""
    comparison = _load_json("marco21_comparacion.json") or build_comparison()
    pen = _analyses_from_phase(_load_json("marco21_hallazgos_penalizados.json"), "penalizado_afirmado")
    apr = _analyses_from_phase(_load_json("marco21_hallazgos_aprobados.json"), "aprobado_afirmado")
    profiles = [{"features": row["features"]} for row in pen]
    rows = []
    for row in pen + apr:
        readings = four_readings(row["analysis"], profiles)
        rows.append(
            {
                "id": row["id"],
                "archivo": row["archivo"],
                "grupo_afirmado": row["group"],
                "lecturas": readings,
            }
        )
    # LOO note if n insufficient
    n_pen = len(pen)
    n_apr = len(apr)
    calibracion = (
        "Datos insuficientes"
        if n_pen < 8 or n_apr < 8
        else "Hold-out/LOO posible; pesos siguen siendo hipótesis"
    )
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "calibracion": calibracion,
        "n_penalizados": n_pen,
        "n_aprobados": n_apr,
        "casos": rows,
        "nota": "Cuatro lecturas distintas. No se publica % de aprobación TikTok.",
        "comparacion_resumen": {
            "solo_penalizados": comparison.get("solo_penalizados"),
            "caso_87a922": comparison.get("caso_87a922"),
        },
    }
    (EVAL_DIR / "marco21_indice.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return payload
