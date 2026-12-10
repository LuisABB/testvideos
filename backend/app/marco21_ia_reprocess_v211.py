"""Reproceso offline Marco 2.1.1-exp: segmentos estructurados sin nuevas llamadas API."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.config import get_settings
from app.dataset_eval import EVAL_DIR
from app.marco21_ia import ia_root
from app.marco21_ia_reprocess import recover_raw_from_analysis
from app.marco21_v211 import (
    EXPERIMENTAL_VERSION_V211,
    FENOMENOS,
    legacy_problematic_filter_count,
    structured_from_raw,
)
from app.penalty_cases import build_penalty_registry
from app.version import DETECTOR_VERSION

log = logging.getLogger("marco21.ia.v211")


def _duration_from_analysis(analysis: dict, raw: dict) -> float | None:
    for key in ("duration_s", "duracion_s"):
        plan = analysis.get("plan") or analysis.get("sampling") or {}
        if isinstance(plan, dict) and plan.get(key) is not None:
            try:
                return float(plan[key])
            except (TypeError, ValueError):
                pass
    motion = analysis.get("motion_summary") or {}
    if motion.get("duration_s") is not None:
        try:
            return float(motion["duration_s"])
        except (TypeError, ValueError):
            pass
    # Fallback: max timestamp_fin in hallazgos
    fins = []
    for h in raw.get("hallazgos") or []:
        if isinstance(h, dict) and h.get("timestamp_fin") is not None:
            try:
                fins.append(float(h["timestamp_fin"]))
            except (TypeError, ValueError):
                pass
    usage = analysis.get("usage") or {}
    if usage.get("duration_s") is not None:
        try:
            return float(usage["duration_s"])
        except (TypeError, ValueError):
            pass
    return max(fins) if fins else None


def reprocess_provider_analysis(analysis: dict, provider: str) -> dict:
    raw = recover_raw_from_analysis(analysis)
    duration = _duration_from_analysis(analysis, raw)
    structured = structured_from_raw(raw, duration_s=duration)
    hallazgos = raw.get("hallazgos") or []
    legacy_n = legacy_problematic_filter_count(hallazgos if isinstance(hallazgos, list) else [])
    fen = structured["informe_fenomenos"]["conteos"]
    still_like = (
        fen["fotografia_fija"]["n_segmentos"]
        + fen["diapositivas"]["n_segmentos"]
        + fen["congelamientos"]["n_segmentos"]
        + fen["plano_real_poco_movimiento"]["n_segmentos"]
    )
    return {
        "case_id": analysis.get("case_id"),
        "archivo": analysis.get("archivo"),
        "asserted_group_meta": analysis.get("asserted_group_meta"),
        "provider": provider,
        "duration_s": duration,
        "legacy_segmentos_problematicos_n": legacy_n,
        "hallazgos_originales_n": len(hallazgos) if isinstance(hallazgos, list) else 0,
        "segmentos_estructurados_n": structured["n_segmentos"],
        "segmentos_fenomeno_still_like_n": still_like,
        "structured": structured,
        "recovered_raw_meta": {
            "repair_mode": raw.get("repair_mode"),
            "parse_error": bool(raw.get("parse_error")),
            "from": raw.get("_recovered_from"),
        },
        "usage": analysis.get("usage"),
    }


def iter_analyses(data_dir: Path | None = None) -> list[tuple[str, str, dict]]:
    root = ia_root(data_dir) / "analyses"
    rows = []
    for provider in ("openai", "claude"):
        folder = root / provider
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            rows.append((provider, path.stem, json.loads(path.read_text(encoding="utf-8"))))
    return rows


def reprocess_all_v211(data_dir: Path | None = None) -> dict:
    by_case: dict[str, dict] = {}
    for provider, case_id, analysis in iter_analyses(data_dir):
        entry = by_case.setdefault(
            case_id,
            {
                "case_id": case_id,
                "archivo": analysis.get("archivo"),
                "asserted_group_meta": analysis.get("asserted_group_meta"),
                "providers": {},
            },
        )
        entry["archivo"] = analysis.get("archivo") or entry.get("archivo")
        entry["asserted_group_meta"] = (
            analysis.get("asserted_group_meta") or entry.get("asserted_group_meta")
        )
        entry["providers"][provider] = reprocess_provider_analysis(analysis, provider)
    casos = [by_case[k] for k in sorted(by_case.keys())]
    return {
        "version_experimental": EXPERIMENTAL_VERSION_V211,
        "detector_produccion": DETECTOR_VERSION,
        "n": len(casos),
        "casos": casos,
        "nota": (
            "Reproceso offline 2.1.1-exp. Sin nuevas llamadas a OpenAI/Claude. "
            "Datos originales intactos. No predice moderación TikTok."
        ),
    }


def _aggregate_fenomenos(casos: list[dict], provider: str, group: str | None = None) -> dict:
    totals = {fen: {"n_segmentos": 0, "duracion_s_union": 0.0, "videos_con": 0} for fen in FENOMENOS}
    n_videos = 0
    for case in casos:
        if group and case.get("asserted_group_meta") != group:
            continue
        prov = (case.get("providers") or {}).get(provider)
        if not prov:
            continue
        n_videos += 1
        counts = (
            ((prov.get("structured") or {}).get("informe_fenomenos") or {}).get("conteos") or {}
        )
        for fen in FENOMENOS:
            item = counts.get(fen) or {}
            n = int(item.get("n_segmentos") or 0)
            totals[fen]["n_segmentos"] += n
            totals[fen]["duracion_s_union"] = round(
                totals[fen]["duracion_s_union"] + float(item.get("duracion_s_union") or 0), 4
            )
            if n > 0:
                totals[fen]["videos_con"] += 1
    return {"n_videos": n_videos, "fenomenos": totals}


def build_before_after(reprocessed: dict) -> dict:
    rows = []
    for case in reprocessed.get("casos") or []:
        for provider, prov in (case.get("providers") or {}).items():
            structured = prov.get("structured") or {}
            informe = structured.get("informe_fenomenos") or {}
            rows.append(
                {
                    "case_id": case.get("case_id"),
                    "archivo": case.get("archivo"),
                    "grupo": case.get("asserted_group_meta"),
                    "provider": provider,
                    "antes_filtro_vocabulario_n": prov.get("legacy_segmentos_problematicos_n"),
                    "despues_hallazgos_estructurados_n": prov.get("segmentos_estructurados_n"),
                    "despues_still_like_n": prov.get("segmentos_fenomeno_still_like_n"),
                    "inconsistencias_n": len(structured.get("inconsistencias_modelo") or []),
                    "conteos": {
                        fen: (informe.get("conteos") or {}).get(fen, {}).get("n_segmentos")
                        for fen in FENOMENOS
                    },
                }
            )
    return {
        "version_experimental": EXPERIMENTAL_VERSION_V211,
        "filas": rows,
        "nota": (
            "Antes = filtro Fase 2 por caracteristica∈vocabulario fijo. "
            "Después = segmentos estructurados tipados (sin coincidencia textual)."
        ),
    }


def collect_inconsistencias(reprocessed: dict) -> list[dict]:
    rows = []
    for case in reprocessed.get("casos") or []:
        for provider, prov in (case.get("providers") or {}).items():
            for issue in ((prov.get("structured") or {}).get("inconsistencias_modelo") or []):
                rows.append(
                    {
                        "case_id": case.get("case_id"),
                        "archivo": case.get("archivo"),
                        "grupo": case.get("asserted_group_meta"),
                        "provider": provider,
                        **issue,
                    }
                )
    return rows


def write_v211_reports(data_dir: Path | None = None, eval_dir: Path | None = None) -> dict:
    eval_dir = eval_dir or EVAL_DIR
    eval_dir.mkdir(parents=True, exist_ok=True)
    reprocessed = reprocess_all_v211(data_dir)
    before_after = build_before_after(reprocessed)
    inconsistencias = collect_inconsistencias(reprocessed)
    agg_openai = {
        "aprobados": _aggregate_fenomenos(reprocessed["casos"], "openai", "aprobado_afirmado"),
        "penalizados": _aggregate_fenomenos(reprocessed["casos"], "openai", "penalizado_afirmado"),
        "todos": _aggregate_fenomenos(reprocessed["casos"], "openai"),
    }
    agg_claude = {
        "aprobados": _aggregate_fenomenos(reprocessed["casos"], "claude", "aprobado_afirmado"),
        "penalizados": _aggregate_fenomenos(reprocessed["casos"], "claude", "penalizado_afirmado"),
        "todos": _aggregate_fenomenos(reprocessed["casos"], "claude"),
    }

    # Persist derived analyses without overwriting originals
    out_root = ia_root(data_dir) / "analyses_v211"
    for case in reprocessed["casos"]:
        for provider, prov in (case.get("providers") or {}).items():
            path = out_root / provider / f"{case['case_id']}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(prov, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    payload = {
        "version_experimental": EXPERIMENTAL_VERSION_V211,
        "detector_produccion": DETECTOR_VERSION,
        "reproceso": reprocessed,
        "antes_despues": before_after,
        "inconsistencias": inconsistencias,
        "agregados": {"openai": agg_openai, "claude": agg_claude},
        "nota": (
            "2.1.1-exp. Originales en data/experimental/ia/analyses/ intactos. "
            "Derivados en analyses_v211/. Sin umbrales de sanción. Sin predicción TikTok."
        ),
    }
    (eval_dir / "marco21_v211_reproceso.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (eval_dir / "marco21_v211_antes_despues.json").write_text(
        json.dumps(before_after, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (eval_dir / "marco21_v211_inconsistencias.json").write_text(
        json.dumps(
            {"version_experimental": EXPERIMENTAL_VERSION_V211, "n": len(inconsistencias), "items": inconsistencias},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (eval_dir / "marco21_v211_conteos_fenomenos.json").write_text(
        json.dumps(
            {"version_experimental": EXPERIMENTAL_VERSION_V211, "openai": agg_openai, "claude": agg_claude},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    md = _render_markdown(payload)
    (eval_dir / "marco21_v211_informe.md").write_text(md, encoding="utf-8")
    log.info(
        "v211 OK | casos=%s inconsistencias=%s | derivados en %s",
        reprocessed["n"],
        len(inconsistencias),
        out_root,
    )
    return payload


def _render_markdown(payload: dict) -> str:
    reprocessed = payload["reproceso"]
    before = payload["antes_despues"]
    inconsistencias = payload["inconsistencias"]
    lines = [
        "# Marco 2.1.1-exp — informe de esquema segmentado",
        "",
        f"Detector producción: {payload['detector_produccion']}. Experimental: {EXPERIMENTAL_VERSION_V211}.",
        "",
        payload["nota"],
        "",
        "## Causa raíz corregida",
        "",
        "1. El booleano global `slideshow` ya no es la categoría única: cada segmento tiene `tipo_visual`.",
        "2. Fase 2 cuenta por campos estructurados (`tipo_visual`, niveles de movimiento), no por texto libre en `caracteristica`.",
        "3. Contradicciones narrativa↔JSON se registran como `inconsistencia_modelo` sin corrección silenciosa.",
        "4. Una fotografía aislada se reporta como fenómeno + duración + proporción; no como infracción.",
        "",
        "## Antes / después (filtro problemáticos)",
        "",
        "| Caso | Grupo | Provider | Antes (vocabulario) | Después (estructurados) | Still-like | Inconsistencias |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for row in before["filas"]:
        lines.append(
            f"| `{row['case_id']}` | {row['grupo']} | {row['provider']} | "
            f"{row['antes_filtro_vocabulario_n']} | {row['despues_hallazgos_estructurados_n']} | "
            f"{row['despues_still_like_n']} | {row['inconsistencias_n']} |"
        )
    lines.extend(["", "## Conteos agregados por fenómeno", ""])
    for provider in ("openai", "claude"):
        lines.append(f"### {provider}")
        lines.append("")
        for group_name, label in (
            ("penalizados", "Penalizados afirmados"),
            ("aprobados", "Aprobados afirmados"),
        ):
            agg = payload["agregados"][provider][group_name]
            lines.append(f"**{label}** (n_videos={agg['n_videos']})")
            lines.append("")
            lines.append("| Fenómeno | segmentos | videos_con | duración_unión_s |")
            lines.append("|---|---:|---:|---:|")
            for fen in FENOMENOS:
                item = agg["fenomenos"][fen]
                lines.append(
                    f"| {fen} | {item['n_segmentos']} | {item['videos_con']} | {item['duracion_s_union']} |"
                )
            lines.append("")

    lines.extend(
        [
            "## Registro de contradicciones",
            "",
            f"Total: {len(inconsistencias)}",
            "",
        ]
    )
    if not inconsistencias:
        lines.append("Ninguna detectada en este reproceso.")
    else:
        lines.append("| Caso | Provider | Código | Detalle | Timestamps |")
        lines.append("|---|---|---|---|---|")
        for item in inconsistencias[:80]:
            lines.append(
                f"| `{item.get('case_id')}` | {item.get('provider')} | `{item.get('codigo')}` | "
                f"{item.get('detalle')} | {item.get('inicio')}–{item.get('fin')} |"
            )
        if len(inconsistencias) > 80:
            lines.append(f"| … | … | … | ({len(inconsistencias) - 80} más en JSON) | … |")
    lines.append("")

    lines.extend(["## Resultados individuales (18 videos)", ""])
    registry = {c["id_tiktok"]: c for c in build_penalty_registry()["casos"]}
    for case in reprocessed["casos"]:
        meta = registry.get(case.get("case_id") or "", {})
        lines.append(f"### `{case.get('case_id')}` — {case.get('archivo')}")
        lines.append("")
        lines.append(f"- Grupo afirmado (meta local): `{case.get('asserted_group_meta')}`")
        if meta:
            lines.append(
                f"- Moderación registrada (aviso usuario / inventario): producto={meta.get('producto')}, "
                f"estado_fuente={meta.get('estado')}. No es dictamen API de TikTok."
            )
        for provider, prov in (case.get("providers") or {}).items():
            st = prov.get("structured") or {}
            informe = st.get("informe_fenomenos") or {}
            lines.append(f"- **{provider}**: hallazgos_orig={prov.get('hallazgos_originales_n')}, "
                         f"antes_filtro={prov.get('legacy_segmentos_problematicos_n')}, "
                         f"segmentos={prov.get('segmentos_estructurados_n')}, "
                         f"inconsistencias={len(st.get('inconsistencias_modelo') or [])}")
            for fen_item in informe.get("fenomenos_encontrados") or []:
                lines.append(
                    f"  - {fen_item['fenomeno']}: n={fen_item['n_segmentos']}, "
                    f"dur={fen_item['duracion_s']}s, prop={fen_item['proporcion_del_video']}"
                )
            derived = len(st.get("campos_derivados") or [])
            missing = len(st.get("campos_no_recuperables") or [])
            lines.append(f"  - campos_derivados≈{derived}, no_recuperables≈{missing}")
        lines.append("")

    lines.extend(
        [
            "## Limitaciones",
            "",
            "- Sin rellamada a modelos: `tipo_visual` y niveles de movimiento pueden quedar `indeterminado`.",
            "- Derivaciones desde narrativa/booleanos legacy están marcadas en `provenance`.",
            "- TRUE/FALSE y avisos de penalización son afirmaciones locales, no evidencia oficial de TikTok.",
            "- Este informe no afirma que el detector predice la moderación de TikTok.",
            "- Marco 2.0.0 y umbrales de producción no se modificaron.",
            "",
        ]
    )
    return "\n".join(lines)
