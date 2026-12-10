"""Reprocesa análisis IA existentes SIN llamar a OpenAI/Claude."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.config import get_settings
from app.dataset_eval import EVAL_DIR
from app.marco21_ia import FP_CANDIDATE, ia_root
from app.marco21_schema import (
    CANONICAL_BOOL_FIELDS,
    STATE_FALSE,
    STATE_TRUE,
    STATE_UNKNOWN,
    coverage_of_fields,
    normalize_provider_payload,
)
from app.penalty_cases import EXPERIMENTAL_VERSION, build_penalty_registry
from app.providers.sequence_contract import parse_json_object
from app.version import DETECTOR_VERSION

log = logging.getLogger("marco21.ia.reprocess")

MIN_KNOWN_FOR_DIFF = 3


def _load_analysis(provider: str, case_id: str, data_dir: Path | None = None) -> dict | None:
    path = ia_root(data_dir) / "analyses" / provider / f"{case_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def recover_raw_from_analysis(analysis: dict) -> dict:
    """Recupera JSON usable desde multimodal_raw (incl. texto truncado con parse_error)."""
    raw = analysis.get("multimodal_raw") or {}
    if not raw.get("parse_error") and any(k for k in raw if k not in {"parse_error", "texto", "repair_mode"}):
        # Ya tiene campos útiles
        if "slideshow" in raw or "persona_real" in raw or "person_visible" in raw:
            return raw
    texto = raw.get("texto")
    if texto:
        recovered = parse_json_object(texto)
        recovered["_recovered_from"] = "multimodal_raw.texto"
        return recovered
    # raw_text si se guardó en corridas futuras
    if analysis.get("raw_text"):
        recovered = parse_json_object(analysis["raw_text"])
        recovered["_recovered_from"] = "raw_text"
        return recovered
    return {
        "parse_error": True,
        "texto": texto or "",
        "repair_mode": "unrecoverable_empty",
        "_recovered_from": "none",
    }


def reprocess_one(analysis: dict, provider: str) -> dict:
    recovered = recover_raw_from_analysis(analysis)
    normalized = normalize_provider_payload(recovered, provider=provider)
    coverage = coverage_of_fields(normalized)
    return {
        "case_id": analysis.get("case_id"),
        "archivo": analysis.get("archivo"),
        "asserted_group_meta": analysis.get("asserted_group_meta"),
        "provider": provider,
        "usage": analysis.get("usage"),
        "motion_summary": analysis.get("motion_summary"),
        "recovered_raw": {
            "repair_mode": recovered.get("repair_mode"),
            "parse_error": bool(recovered.get("parse_error")),
            "from": recovered.get("_recovered_from"),
            "keys": sorted(k for k in recovered.keys() if not str(k).startswith("_")),
        },
        "normalized": normalized,
        "coverage": coverage,
        "original_features_slideshow": (analysis.get("features") or {}).get("slideshow"),
    }


def iter_case_ids(data_dir: Path | None = None) -> list[str]:
    root = ia_root(data_dir) / "analyses"
    ids = set()
    for provider in ("openai", "claude"):
        folder = root / provider
        if folder.is_dir():
            ids.update(p.stem for p in folder.glob("*.json"))
    return sorted(ids)


def reprocess_all(data_dir: Path | None = None) -> dict:
    rows = []
    for case_id in iter_case_ids(data_dir):
        entry = {"case_id": case_id, "providers": {}}
        for provider in ("openai", "claude"):
            analysis = _load_analysis(provider, case_id, data_dir)
            if not analysis:
                continue
            entry["providers"][provider] = reprocess_one(analysis, provider)
            entry["archivo"] = analysis.get("archivo")
            entry["asserted_group_meta"] = analysis.get("asserted_group_meta")
        rows.append(entry)
    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "n": len(rows),
        "casos": rows,
        "nota": "Reproceso offline. No hubo nuevas llamadas a OpenAI/Claude.",
    }


def _group_rows(reprocessed: dict, group: str, provider: str = "claude") -> list[dict]:
    """Por defecto Claude: OpenAI quedó sin content recuperable en esta corrida."""
    out = []
    for case in reprocessed.get("casos") or []:
        if case.get("asserted_group_meta") != group:
            continue
        prov = (case.get("providers") or {}).get(provider)
        if not prov:
            continue
        out.append(prov)
    return out


def field_stats(rows: list[dict], field: str) -> dict:
    states = []
    for row in rows:
        item = ((row.get("normalized") or {}).get("fields") or {}).get(field) or {}
        states.append(item.get("state", STATE_UNKNOWN))
    n = len(states)
    true_n = sum(1 for s in states if s == STATE_TRUE)
    false_n = sum(1 for s in states if s == STATE_FALSE)
    unk_n = sum(1 for s in states if s == STATE_UNKNOWN)
    known = true_n + false_n
    return {
        "n_total": n,
        "n_known": known,
        "n_true": true_n,
        "n_false": false_n,
        "n_unknown": unk_n,
        "freq_true_known": round(true_n / known, 4) if known else None,
        "freq_false_known": round(false_n / known, 4) if known else None,
        "freq_unknown_all": round(unk_n / n, 4) if n else None,
        "coverage": round(known / n, 4) if n else 0.0,
        "suficiente": known >= MIN_KNOWN_FOR_DIFF,
    }


def build_phase3_from_reprocess(reprocessed: dict, provider: str = "claude") -> dict:
    approved = _group_rows(reprocessed, "aprobado_afirmado", provider)
    penalized = _group_rows(reprocessed, "penalizado_afirmado", provider)
    columns = {}
    only_apr, only_pen, shared, insufficient = [], [], [], []
    for field in CANONICAL_BOOL_FIELDS:
        a = field_stats(approved, field)
        p = field_stats(penalized, field)
        diff = None
        if a["freq_true_known"] is not None and p["freq_true_known"] is not None:
            diff = round(a["freq_true_known"] - p["freq_true_known"], 4)
        status = "ok"
        if not a["suficiente"] or not p["suficiente"]:
            status = "insuficiente"
            insufficient.append(field)
        columns[field] = {
            "aprobados": a,
            "penalizados": p,
            "diferencia_freq_true": diff,
            "estado": status,
        }
        if status != "ok":
            continue
        # Patrones mayoritarios (>=0.6 true entre conocidos)
        a_maj = (a["freq_true_known"] or 0) >= 0.6
        p_maj = (p["freq_true_known"] or 0) >= 0.6
        if a_maj and not p_maj:
            only_apr.append(field)
        elif p_maj and not a_maj:
            only_pen.append(field)
        elif a_maj and p_maj:
            shared.append(field)

    contradictions = []
    for row in approved:
        fields = (row.get("normalized") or {}).get("fields") or {}
        flags = {
            "slideshow_detected": (fields.get("slideshow_detected") or {}).get("state"),
            "static_image_detected": (fields.get("static_image_detected") or {}).get("state"),
            "screen_recording_detected": (fields.get("screen_recording_detected") or {}).get("state"),
        }
        if any(v == STATE_TRUE for v in flags.values()):
            contradictions.append(
                {
                    "case_id": row.get("case_id"),
                    "archivo": row.get("archivo"),
                    "flags": flags,
                    "nota": "Aprobado afirmado con rasgos still-frame en esquema normalizado",
                }
            )

    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "provider_fuente": provider,
        "n_aprobados": len(approved),
        "n_penalizados": len(penalized),
        "campos": columns,
        "solo_aprobados": only_apr,
        "solo_penalizados": only_pen,
        "compartidas": shared,
        "insuficientes": insufficient,
        "aprobados_que_contradicen": contradictions,
        "nota": (
            "null/unknown no cuenta como false. Diferencias solo con cobertura suficiente "
            f"(n_known>={MIN_KNOWN_FOR_DIFF} por grupo)."
        ),
    }


def build_phase4_from_reprocess(reprocessed: dict) -> dict:
    comparisons = []
    comparable = coincidentes = desacuerdos = 0
    unk_pairs = 0
    for case in reprocessed.get("casos") or []:
        o = (case.get("providers") or {}).get("openai")
        c = (case.get("providers") or {}).get("claude")
        if not o or not c:
            continue
        o_fields = (o.get("normalized") or {}).get("fields") or {}
        c_fields = (c.get("normalized") or {}).get("fields") or {}
        field_rows = []
        case_comp = case_agree = case_dis = 0
        for field in CANONICAL_BOOL_FIELDS:
            os_ = (o_fields.get(field) or {}).get("state", STATE_UNKNOWN)
            cs_ = (c_fields.get(field) or {}).get("state", STATE_UNKNOWN)
            if os_ == STATE_UNKNOWN or cs_ == STATE_UNKNOWN:
                status = "unknown_pair"
                unk_pairs += 1
            else:
                status = "agree" if os_ == cs_ else "disagree"
                comparable += 1
                case_comp += 1
                if status == "agree":
                    coincidentes += 1
                    case_agree += 1
                else:
                    desacuerdos += 1
                    case_dis += 1
            field_rows.append({"campo": field, "openai": os_, "claude": cs_, "status": status})
        comparisons.append(
            {
                "case_id": case.get("case_id"),
                "archivo": case.get("archivo"),
                "campos": field_rows,
                "comparables": case_comp,
                "coincidentes": case_agree,
                "desacuerdos": case_dis,
                "cobertura_openai": (o.get("coverage") or {}).get("coverage"),
                "cobertura_claude": (c.get("coverage") or {}).get("coverage"),
            }
        )
    if comparable == 0:
        acuerdo: float | str | None = "N/A"
    else:
        acuerdo = round(coincidentes / comparable, 4)
    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "n_videos": len(comparisons),
        "campos_comparables": comparable,
        "campos_coincidentes": coincidentes,
        "desacuerdos": desacuerdos,
        "pares_unknown": unk_pairs,
        "acuerdo": acuerdo,
        "comparaciones": comparisons,
        "nota": (
            "Acuerdo solo sobre pares true/false conocidos en ambos. "
            "Si no hay comparables, acuerdo=N/A (nunca None)."
        ),
        "ganador": None,
    }


def audit_penalized(reprocessed: dict, provider: str = "claude") -> dict:
    registry = {c["id_tiktok"]: c for c in build_penalty_registry()["casos"]}
    rows = []
    for case in reprocessed.get("casos") or []:
        if case.get("asserted_group_meta") != "penalizado_afirmado":
            continue
        prov = (case.get("providers") or {}).get(provider)
        if not prov:
            continue
        fields = (prov.get("normalized") or {}).get("fields") or {}
        meta = registry.get(case.get("case_id") or "", {})
        rows.append(
            {
                "id_tiktok": case.get("case_id"),
                "producto": meta.get("producto"),
                "archivo": case.get("archivo"),
                "person_visible": (fields.get("person_visible") or {}).get("state"),
                "physical_product_visible": (fields.get("physical_product_visible") or {}).get("state"),
                "person_moving": (fields.get("person_moving") or {}).get("state"),
                "product_moving": (fields.get("product_moving") or {}).get("state"),
                "camera_moving": (fields.get("camera_moving") or {}).get("state"),
                "static_image_detected": (fields.get("static_image_detected") or {}).get("state"),
                "slideshow_detected": (fields.get("slideshow_detected") or {}).get("state"),
                "screen_recording_detected": (fields.get("screen_recording_detected") or {}).get("state"),
                "static_segments_n": len((prov.get("normalized") or {}).get("static_segments") or []),
                "evidence_timestamps_n": len((prov.get("normalized") or {}).get("evidence_timestamps") or []),
                "visual_description": (prov.get("normalized") or {}).get("visual_description"),
                "coverage": prov.get("coverage"),
                "limitations": (prov.get("normalized") or {}).get("limitations"),
                "evidencia_suficiente": (prov.get("coverage") or {}).get("known", 0) >= MIN_KNOWN_FOR_DIFF,
            }
        )
    return {
        "provider_fuente": provider,
        "casos": rows,
        "nota": "Sin forzar clasificación de riesgo. unknown = no evaluado.",
    }


def write_offline_reports(data_dir: Path | None = None) -> dict:
    reprocessed = reprocess_all(data_dir)
    # Prefer Claude for group profiles (recuperable); document OpenAI emptiness.
    phase3 = build_phase3_from_reprocess(reprocessed, provider="claude")
    phase4 = build_phase4_from_reprocess(reprocessed)
    penalized_audit = audit_penalized(reprocessed, provider="claude")

    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "marco21_ia_reproceso.json").write_text(
        json.dumps(reprocessed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_ia_comparacion.json").write_text(
        json.dumps(phase3, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_ia_desacuerdos.json").write_text(
        json.dumps(phase4, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_ia_auditoria_penalizados.json").write_text(
        json.dumps(penalized_audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    diag = _diagnosis_markdown(reprocessed, phase3, phase4, penalized_audit)
    (EVAL_DIR / "marco21_ia_diagnostico.md").write_text(diag, encoding="utf-8")
    (EVAL_DIR / "marco21_ia_comparacion.md").write_text(_phase3_md(phase3), encoding="utf-8")
    (EVAL_DIR / "marco21_ia_desacuerdos.md").write_text(_phase4_md(phase4), encoding="utf-8")
    (EVAL_DIR / "marco21_ia_cobertura.md").write_text(_coverage_md(reprocessed), encoding="utf-8")

    log.info(
        "Reproceso OK | phase3 solo_pen=%s solo_apr=%s | phase4 acuerdo=%s comparables=%s",
        phase3["solo_penalizados"],
        phase3["solo_aprobados"],
        phase4["acuerdo"],
        phase4["campos_comparables"],
    )
    return {
        "reproceso": reprocessed,
        "fase3": phase3,
        "fase4": phase4,
        "penalizados": penalized_audit,
    }


def _diagnosis_markdown(reprocessed, phase3, phase4, penalized) -> str:
    openai_empty = 0
    claude_recovered = 0
    for case in reprocessed["casos"]:
        o = (case.get("providers") or {}).get("openai") or {}
        c = (case.get("providers") or {}).get("claude") or {}
        if (o.get("coverage") or {}).get("known", 0) == 0:
            openai_empty += 1
        if (c.get("coverage") or {}).get("known", 0) > 0:
            claude_recovered += 1
    sample_claude = None
    for case in reprocessed["casos"]:
        c = (case.get("providers") or {}).get("claude")
        if c and (c.get("coverage") or {}).get("known", 0) > 0:
            sample_claude = c
            break
    sample_openai = None
    for case in reprocessed["casos"]:
        o = (case.get("providers") or {}).get("openai")
        if o:
            sample_openai = o
            break
    lines = [
        "# Diagnóstico Marco 2.1 IA — causa raíz",
        "",
        "## Causa raíz",
        "",
        "1. **Truncamiento por `max_completion_tokens`/`max_tokens` = 1600**: ambos proveedores agotaron el tope (usage.completion_tokens=1600). El JSON quedó incompleto (cortado dentro de `hallazgos`).",
        "2. **Parser antiguo**: `parse_json_object` fallaba con JSON truncado y guardaba solo `texto[:2000]` con `parse_error=true`, sin reparar.",
        "3. **Normalizador**: al recibir solo `{parse_error, texto}`, `features.slideshow` y el resto quedaban `None`. El comparador trataba eso como “sin señal” → `solo_apr=[]`, `campos_comparados=0`.",
        "4. **OpenAI (`gpt-6.1-terra`)**: además, `message.content` quedó vacío en disco (`texto=\"\"`) pese a completion_tokens=1600. No hay respuesta textual recuperable offline para OpenAI en esta corrida (posible salida en reasoning/otro campo no persistido).",
        "5. **Claude**: el texto truncado en `multimodal_raw.texto` **sí** contiene los booleanos del schema; con reparación offline se recuperan 18/18.",
        "",
        f"- OpenAI sin campos conocidos tras reproceso: **{openai_empty}/18**",
        f"- Claude con campos recuperados: **{claude_recovered}/18**",
        f"- Fase 3 (fuente Claude): solo_pen={phase3['solo_penalizados']}, solo_apr={phase3['solo_aprobados']}, insuficientes={len(phase3['insuficientes'])}",
        f"- Fase 4: acuerdo={phase4['acuerdo']}, comparables={phase4['campos_comparables']}",
        "",
        "## Ejemplo OpenAI (no recuperable)",
        "",
        "```json",
        json.dumps(
            {
                "recovered_raw": (sample_openai or {}).get("recovered_raw"),
                "coverage": (sample_openai or {}).get("coverage"),
                "original_features_slideshow": (sample_openai or {}).get("original_features_slideshow"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        "```",
        "",
        "## Ejemplo Claude (recuperado)",
        "",
        "```json",
        json.dumps(
            {
                "archivo": (sample_claude or {}).get("archivo"),
                "recovered_raw": (sample_claude or {}).get("recovered_raw"),
                "fields": {
                    k: v.get("state")
                    for k, v in (((sample_claude or {}).get("normalized") or {}).get("fields") or {}).items()
                },
                "visual_description": ((sample_claude or {}).get("normalized") or {}).get("visual_description"),
                "coverage": (sample_claude or {}).get("coverage"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        "```",
        "",
        "## Esquema normalizado",
        "",
        ", ".join(CANONICAL_BOOL_FIELDS),
        "",
        "Cada campo: estado `true` | `false` | `unknown`. `null` ≠ `false`.",
        "",
        "## Penalizados (Claude)",
        "",
    ]
    for row in penalized.get("casos") or []:
        lines.append(
            f"- `{row['id_tiktok']}` ({row.get('producto')}): slideshow={row['slideshow_detected']}, "
            f"static={row['static_image_detected']}, person={row['person_visible']}, "
            f"product={row['physical_product_visible']}, evidencia_suficiente={row['evidencia_suficiente']}"
        )
    lines.append("")
    return "\n".join(lines)


def _phase3_md(phase3: dict) -> str:
    lines = [
        "# Comparación IA corregida (Fase 3)",
        "",
        phase3["nota"],
        f"Fuente: {phase3['provider_fuente']}. n_apr={phase3['n_aprobados']} n_pen={phase3['n_penalizados']}.",
        "",
        "| Campo | known T | known F | cov T | cov F | true T | true F | false T | false F | unk T | unk F | Δ true | estado |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for field, col in phase3["campos"].items():
        a, p = col["aprobados"], col["penalizados"]
        lines.append(
            f"| {field} | {a['n_known']} | {p['n_known']} | {a['coverage']} | {p['coverage']} | "
            f"{a['n_true']} | {p['n_true']} | {a['n_false']} | {p['n_false']} | "
            f"{a['n_unknown']} | {p['n_unknown']} | {col['diferencia_freq_true']} | {col['estado']} |"
        )
    lines.extend(
        [
            "",
            f"solo_aprobados: {', '.join(phase3['solo_aprobados']) or '—'}",
            f"solo_penalizados: {', '.join(phase3['solo_penalizados']) or '—'}",
            f"compartidas: {', '.join(phase3['compartidas']) or '—'}",
            f"insuficientes: {', '.join(phase3['insuficientes']) or '—'}",
            "",
        ]
    )
    return "\n".join(lines)


def _phase4_md(phase4: dict) -> str:
    return "\n".join(
        [
            "# Desacuerdos OpenAI vs Claude (corregido)",
            "",
            phase4["nota"],
            "",
            f"Videos: {phase4['n_videos']}. Comparables: {phase4['campos_comparables']}. "
            f"Coincidentes: {phase4['campos_coincidentes']}. Desacuerdos: {phase4['desacuerdos']}. "
            f"Pares unknown: {phase4['pares_unknown']}.",
            f"**Acuerdo: {phase4['acuerdo']}**",
            "",
        ]
    )


def _coverage_md(reprocessed: dict) -> str:
    lines = [
        "# Cobertura 18 videos (reproceso offline)",
        "",
        "| Caso | Grupo | OpenAI known | OpenAI cov | Claude known | Claude cov | repair Claude |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for case in reprocessed["casos"]:
        o = (case.get("providers") or {}).get("openai") or {}
        c = (case.get("providers") or {}).get("claude") or {}
        lines.append(
            f"| `{case.get('case_id')}` | {case.get('asserted_group_meta')} | "
            f"{(o.get('coverage') or {}).get('known')} | {(o.get('coverage') or {}).get('coverage')} | "
            f"{(c.get('coverage') or {}).get('known')} | {(c.get('coverage') or {}).get('coverage')} | "
            f"{(c.get('recovered_raw') or {}).get('repair_mode')} |"
        )
    lines.append("")
    return "\n".join(lines)
