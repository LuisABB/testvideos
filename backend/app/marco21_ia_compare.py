"""Fases 3–4: comparación de perfiles IA y desacuerdos OpenAI vs Claude."""

from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

from app.config import PROJECT_ROOT, get_settings
from app.dataset_eval import EVAL_DIR
from app.marco21_ia import (
    FP_CANDIDATE,
    analyze_one_ia,
    ia_root,
    require_claude,
    require_openai,
)

log = logging.getLogger("marco21.ia.compare")
from app.penalty_cases import EXPERIMENTAL_VERSION, build_penalty_registry
from app.providers.claude_sequence import ClaudeSequenceProvider
from app.providers.openai_sequence import OpenAISequenceProvider
from app.providers.sequence_contract import SCHEMA_BOOL_KEYS
from app.version import DETECTOR_VERSION


def _load(name: str) -> dict:
    path = EVAL_DIR / name
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(payload: dict, group: str) -> list[dict]:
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
                "hallazgos": (analysis.get("features") or {}).get("hallazgos") or [],
                "segmentos_problematicos": item.get("segmentos_problematicos") or [],
            }
        )
    return rows


def _rate(rows: list[dict], key: str) -> dict:
    known = [row["features"].get(key) for row in rows if row["features"].get(key) is not None]
    if not known:
        return {"n": 0, "tasa": None}
    return {"n": len(known), "tasa": round(sum(1 for v in known if bool(v)) / len(known), 4)}


def build_ia_comparison() -> dict:
    approved = _rows(_load("marco21_ia_perfil_aprobados.json"), "aprobado_afirmado")
    penalized = _rows(_load("marco21_ia_perfil_penalizados.json"), "penalizado_afirmado")
    columns = {}
    for key in SCHEMA_BOOL_KEYS:
        columns[key] = {
            "aprobados": _rate(approved, key),
            "penalizados": _rate(penalized, key),
        }

    def majority(rows: list[dict], min_rate: float = 0.6) -> list[str]:
        names = []
        for key in SCHEMA_BOOL_KEYS:
            rate = _rate(rows, key)
            if rate["tasa"] is not None and rate["n"] and rate["tasa"] >= min_rate:
                names.append(key)
        return names

    common_apr = majority(approved)
    common_pen = majority(penalized)
    only_apr = sorted(set(common_apr) - set(common_pen))
    only_pen = sorted(set(common_pen) - set(common_apr))
    shared = sorted(set(common_apr) & set(common_pen))

    contradictions = []
    for row in approved:
        feats = row["features"]
        if feats.get("slideshow") or feats.get("fotos_pantalla_completa") or feats.get("congelamientos_prolongados"):
            contradictions.append(
                {
                    "id": row["id"],
                    "archivo": row["archivo"],
                    "grupo_afirmado": "aprobado_afirmado",
                    "patron": "rasgos tipicamente asociados a still-frame en un afirmado-aprobado",
                    "features": {
                        "slideshow": feats.get("slideshow"),
                        "fotos_pantalla_completa": feats.get("fotos_pantalla_completa"),
                        "congelamientos_prolongados": feats.get("congelamientos_prolongados"),
                        "tramo_quieto_max_s": feats.get("tramo_quieto_max_s"),
                    },
                }
            )

    problematic_segments = []
    for row in penalized:
        for seg in row.get("segmentos_problematicos") or row.get("hallazgos") or []:
            problematic_segments.append(
                {
                    "id": row["id"],
                    "archivo": row["archivo"],
                    "timestamp_inicio": seg.get("timestamp_inicio"),
                    "timestamp_fin": seg.get("timestamp_fin"),
                    "caracteristica": seg.get("caracteristica"),
                    "descripcion_visual": seg.get("descripcion_visual"),
                }
            )

    fp = next((row for row in approved if row["archivo"] == FP_CANDIDATE), None)
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "fuente": "analisis_ia_multimodal",
        "n_aprobados": len(approved),
        "n_penalizados": len(penalized),
        "tasas_booleanas": columns,
        "solo_aprobados": only_apr,
        "solo_penalizados": only_pen,
        "compartidas": shared,
        "aprobados_que_contradicen": contradictions,
        "segmentos_problematicos_penalizados": problematic_segments,
        "caso_87a922": {
            "archivo": fp["archivo"],
            "features": fp["features"],
        }
        if fp
        else None,
        "nota": (
            "Comparación descriptiva de perfiles IA. Sin causalidad automática. "
            "Sin reglas inventadas de TikTok. No fuerza TRUE > FALSE."
        ),
    }
    return payload


def write_phase3() -> dict:
    log.info("===== Fase 3: comparación de perfiles IA =====")
    comparison = build_ia_comparison()
    (EVAL_DIR / "marco21_ia_comparacion.json").write_text(
        json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_ia_comparacion.md").write_text(_render_comparison_md(comparison), encoding="utf-8")
    with (EVAL_DIR / "marco21_ia_comparacion.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["caracteristica", "tasa_aprobados", "n_aprobados", "tasa_penalizados", "n_penalizados"])
        for key, item in comparison["tasas_booleanas"].items():
            a = item["aprobados"]
            p = item["penalizados"]
            writer.writerow([key, a.get("tasa"), a.get("n"), p.get("tasa"), p.get("n")])
    log.info(
        "Fase 3 OK | n_apr=%s n_pen=%s | solo_apr=%s | solo_pen=%s | contradicciones=%s",
        comparison["n_aprobados"],
        comparison["n_penalizados"],
        comparison["solo_aprobados"],
        comparison["solo_penalizados"],
        len(comparison.get("aprobados_que_contradicen") or []),
    )
    return comparison


def _render_comparison_md(payload: dict) -> str:
    lines = [
        "# Comparación IA — aprobados vs penalizados",
        "",
        payload["nota"],
        "",
        f"n aprobados={payload['n_aprobados']}, n penalizados={payload['n_penalizados']}.",
        "",
        "## Qué hacen los aprobados que no destacan en penalizados",
        "",
        ", ".join(payload["solo_aprobados"]) or "—",
        "",
        "## Qué hacen los penalizados que no destacan en aprobados",
        "",
        ", ".join(payload["solo_penalizados"]) or "—",
        "",
        "## Características compartidas",
        "",
        ", ".join(payload["compartidas"]) or "—",
        "",
        "## Aprobados que contradicen una posible regla",
        "",
    ]
    if not payload["aprobados_que_contradicen"]:
        lines.append("Ninguno con slideshow/fotos a pantalla completa/congelados según la IA.")
    for item in payload["aprobados_que_contradicen"]:
        lines.append(f"- `{item['archivo']}`: {item['patron']} → {item['features']}")
    lines.extend(["", "## Segmentos problemáticos (penalizados)", ""])
    if not payload["segmentos_problematicos_penalizados"]:
        lines.append("La IA no devolvió segmentos etiquetados como problemáticos.")
    for seg in payload["segmentos_problematicos_penalizados"]:
        lines.append(
            f"- `{seg['archivo']}` {seg.get('timestamp_inicio')}–{seg.get('timestamp_fin')} s: "
            f"{seg.get('caracteristica')} — {seg.get('descripcion_visual')}"
        )
    lines.append("")
    return "\n".join(lines)


def _case_paths_for_dual() -> list[tuple[Path, str, str]]:
    """Lista (path, case_id, group) para dual: 13 TRUE + 5 FALSE."""
    cases = []
    for path in sorted((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4")):
        cases.append((path, path.stem, "aprobado_afirmado"))
    for case in build_penalty_registry()["casos"]:
        if case["estado"] != "disponible" or not case.get("ruta_relativa"):
            continue
        path = PROJECT_ROOT / case["ruta_relativa"]
        cases.append((path, case["id_tiktok"], "penalizado_afirmado"))
    return cases


def _load_ia_analysis(case_id: str, provider: str, data_dir: Path | None = None) -> dict | None:
    path = ia_root(data_dir) / "analyses" / provider / f"{case_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _field_disagreements(openai_feats: dict, claude_feats: dict) -> list[dict]:
    diffs = []
    for key in SCHEMA_BOOL_KEYS:
        a = openai_feats.get(key)
        b = claude_feats.get(key)
        if a is None and b is None:
            continue
        if bool(a) != bool(b) if (a is not None and b is not None) else a != b:
            diffs.append({"campo": key, "openai": a, "claude": b})
    return diffs


def run_phase4_dual(
    *,
    data_dir: Path | None = None,
    openai_provider=None,
    claude_provider=None,
    reuse_openai: bool = True,
) -> dict:
    """Compara OpenAI vs Claude sobre los mismos videos/frames."""
    if openai_provider is None:
        require_openai(multimodal=True)
        openai_provider = OpenAISequenceProvider(allow_external=True, experimental_flag=True)
    if claude_provider is None:
        require_claude(multimodal=True)
        claude_provider = ClaudeSequenceProvider(allow_external=True, experimental_flag=True)

    cases = _case_paths_for_dual()
    log.info("===== Fase 4: OpenAI vs Claude (%s videos) =====", len(cases))
    comparisons = []
    agree_fields = 0
    compared_fields = 0
    for index, (path, case_id, group) in enumerate(cases, start=1):
        log.info("Fase 4 [%s/%s] %s", index, len(cases), path.name)
        openai_analysis = None
        if reuse_openai:
            openai_analysis = _load_ia_analysis(case_id, "openai", data_dir)
            if openai_analysis:
                log.info("  reutiliza análisis OpenAI previo")
        if openai_analysis is None:
            openai_analysis = analyze_one_ia(
                path,
                case_id,
                provider_name="openai",
                asserted_group=group,
                data_dir=data_dir,
                provider=openai_provider,
            )
        claude_analysis = analyze_one_ia(
            path,
            case_id,
            provider_name="claude",
            asserted_group=group,
            data_dir=data_dir,
            provider=claude_provider,
        )
        o_feats = openai_analysis.get("features") or {}
        c_feats = claude_analysis.get("features") or {}
        diffs = _field_disagreements(o_feats, c_feats)
        for key in SCHEMA_BOOL_KEYS:
            a = o_feats.get(key)
            b = c_feats.get(key)
            if a is None or b is None:
                continue
            compared_fields += 1
            if bool(a) == bool(b):
                agree_fields += 1
        log.info("  desacuerdos campos=%s", len(diffs))
        comparisons.append(
            {
                "case_id": case_id,
                "archivo": path.name,
                "grupo_meta": group,
                "desacuerdos_campos": diffs,
                "n_desacuerdos": len(diffs),
                "openai_usage": openai_analysis.get("usage"),
                "claude_usage": claude_analysis.get("usage"),
            }
        )

    agreement_rate = round(agree_fields / compared_fields, 4) if compared_fields else None
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "fase": 4,
        "n_videos": len(comparisons),
        "campos_comparados": compared_fields,
        "campos_de_acuerdo": agree_fields,
        "tasa_acuerdo_campos": agreement_rate,
        "comparaciones": comparisons,
        "nota": (
            "Desacuerdos OpenAI vs Claude sobre los mismos fotogramas. "
            "No se declara un proveedor ganador sin estas métricas."
        ),
        "ganador": None,
    }
    (EVAL_DIR / "marco21_ia_desacuerdos.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_ia_desacuerdos.md").write_text(_render_dual_md(payload), encoding="utf-8")
    return payload


def _render_dual_md(payload: dict) -> str:
    lines = [
        "# Desacuerdos OpenAI vs Claude",
        "",
        payload["nota"],
        "",
        f"Videos: {payload['n_videos']}. Acuerdo campos: {payload['tasa_acuerdo_campos']} "
        f"({payload['campos_de_acuerdo']}/{payload['campos_comparados']}).",
        "",
        "| Caso | Desacuerdos |",
        "|---|---:|",
    ]
    for item in payload["comparaciones"]:
        lines.append(f"| `{item['archivo']}` | {item['n_desacuerdos']} |")
    lines.append("")
    return "\n".join(lines)
