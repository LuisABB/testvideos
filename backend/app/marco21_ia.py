"""Investigación visual real Marco 2.1 IA — sin fallback silencioso a OpenCV."""

from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path

from app.config import PROJECT_ROOT, default_thresholds, get_settings
from app.dataset_eval import EVAL_DIR
from app.db import get_thresholds
from app.frame_sequences import extract_sequences
from app.penalty_cases import EXPERIMENTAL_VERSION, build_penalty_registry, write_phase0
from app.providers.claude_sequence import ClaudeSequenceProvider, claude_provider_status
from app.providers.openai_sequence import OpenAISequenceProvider, sequence_provider_status
from app.providers.sequence_contract import SCHEMA_BOOL_KEYS
from app.marco21_v211 import (
    EXPERIMENTAL_VERSION_V211,
    legacy_problematic_filter_count,
    segment_matches_fenomeno,
    structured_from_raw,
)
from app.version import DETECTOR_VERSION

FP_CANDIDATE = "87a92295413dc441eff85a33f4ef617f.mp4"
FEATURE_BOOLS = SCHEMA_BOOL_KEYS

log = logging.getLogger("marco21.ia")


def configure_ia_logging(level: int = logging.INFO) -> None:
    """Configura logs a stdout con flush inmediato (para seguir el progreso en terminal)."""
    root = logging.getLogger("marco21")
    if root.handlers:
        root.setLevel(level)
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))
    handler.setLevel(level)
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False


class MultimodalRequiredError(RuntimeError):
    """Se exige proveedor multimodal; no se usa OpenCV como sustituto."""


def ia_root(data_dir: Path | None = None) -> Path:
    root = (data_dir or get_settings().data_dir) / "experimental" / "ia"
    root.mkdir(parents=True, exist_ok=True)
    return root


def experimental_frames_root(data_dir: Path | None = None) -> Path:
    """Frames compartidos (mismo muestreo) bajo data/experimental/frames."""
    root = (data_dir or get_settings().data_dir) / "experimental" / "frames"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _thresholds() -> dict:
    try:
        return get_thresholds()
    except Exception:
        return default_thresholds()


def require_openai(*, multimodal: bool = True) -> dict:
    allow = bool(_thresholds().get("allow_external_ai")) or multimodal
    status = sequence_provider_status(allow_external=allow, experimental_flag=multimodal)
    if not status["available"]:
        raise MultimodalRequiredError(
            f"OpenAI multimodal no disponible: {status['detail']}. "
            "Configura AI_PROVIDER=openai|both y OPENAI_API_KEY. Sin fallback OpenCV."
        )
    return status


def require_claude(*, multimodal: bool = True) -> dict:
    allow = bool(_thresholds().get("allow_external_ai")) or multimodal
    status = claude_provider_status(allow_external=allow, experimental_flag=multimodal)
    if not status["available"]:
        raise MultimodalRequiredError(
            f"Claude no disponible: {status['detail']}. "
            "Configura ANTHROPIC_API_KEY. Sin fallback OpenCV."
        )
    return status


def archive_opencv_outputs(eval_dir: Path | None = None, data_dir: Path | None = None) -> dict:
    """Mueve artefactos opencv_proxy fuera del árbol de investigación IA si aún existen."""
    eval_dir = eval_dir or EVAL_DIR
    data = data_dir or get_settings().data_dir
    dest_eval = eval_dir / "archivo_opencv_proxy"
    dest_data = data / "experimental" / "archivo_opencv_proxy"
    dest_eval.mkdir(parents=True, exist_ok=True)
    dest_data.mkdir(parents=True, exist_ok=True)
    moved = []
    for name in (
        "marco21_hallazgos_aprobados.json",
        "marco21_hallazgos_penalizados.json",
        "marco21_comparacion.json",
        "marco21_comparacion.md",
        "marco21_comparacion.csv",
        "marco21_hipotesis.json",
        "marco21_hipotesis.md",
        "marco21_indice.json",
    ):
        src = eval_dir / name
        if src.is_file():
            target = dest_eval / name
            if not target.exists():
                shutil.move(str(src), str(target))
                moved.append(str(target))
    analyses = data / "experimental" / "analyses"
    if analyses.is_dir() and not (dest_data / "analyses").exists():
        shutil.move(str(analyses), str(dest_data / "analyses"))
        moved.append(str(dest_data / "analyses"))
    note = eval_dir / "marco21_ia_auditoria_precondicion.md"
    if not note.is_file():
        note.write_text(
            "# Auditoría: salidas OpenCV archivadas. No son investigación multimodal.\n",
            encoding="utf-8",
        )
    return {"moved": moved, "eval_archive": str(dest_eval), "data_archive": str(dest_data)}


def _load_or_extract_plan(path: Path, case_id: str, data_dir: Path | None) -> dict:
    frames_dir = experimental_frames_root(data_dir) / case_id
    index_path = frames_dir / "index.json"
    if index_path.is_file():
        plan = json.loads(index_path.read_text(encoding="utf-8"))
        if plan.get("secuencias") and plan.get("frames"):
            # Ensure frame paths still exist.
            if all(Path(frame["path"]).is_file() for frame in plan["frames"][:3]):
                return plan
    return extract_sequences(path, frames_dir, base_fps=2.0, settings=_thresholds())


def analyze_one_ia(
    path: Path,
    case_id: str,
    *,
    provider_name: str = "openai",
    asserted_group: str | None = None,
    data_dir: Path | None = None,
    multimodal: bool = True,
    provider=None,
) -> dict:
    """Analiza un MP4 con IA. Falla si el proveedor no responde OK."""
    before = default_thresholds()
    root = ia_root(data_dir)
    started = time.monotonic()
    log.info("→ %s | archivo=%s | extrayendo/reutilizando frames…", provider_name, path.name)
    plan = _load_or_extract_plan(path, case_id, data_dir)
    n_frames = plan.get("n_frames") or 0
    n_seq = len(plan.get("secuencias") or [])
    log.info(
        "  frames=%s secuencias=%s duración=%.2fs → llamando %s…",
        n_frames,
        n_seq,
        float(plan.get("duration_s") or 0),
        provider_name,
    )
    if provider is None:
        if provider_name == "claude":
            require_claude(multimodal=multimodal)
            provider = ClaudeSequenceProvider(allow_external=True, experimental_flag=True)
        else:
            require_openai(multimodal=multimodal)
            provider = OpenAISequenceProvider(allow_external=True, experimental_flag=True)
    usage_path = root / "usage" / provider.name / f"{case_id}.json"
    result = provider.analyze_sequences(plan.get("secuencias") or [], usage_path=usage_path)
    if result.get("status") != "ok" or not result.get("resultado"):
        log.error("✗ %s falló para %s: %s", provider.name, case_id, result.get("detail"))
        raise MultimodalRequiredError(
            f"{provider.name} falló para {case_id}: {result.get('detail') or result.get('status')}"
        )
    multimodal_raw = result["resultado"]
    features = _normalize_features(multimodal_raw, plan)
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "investigacion": "ia_multimodal",
        "case_id": case_id,
        "archivo": path.name,
        "ruta": str(path),
        "asserted_group_meta": asserted_group,
        "modo_analisis": provider.name,
        "proveedor": provider.name,
        "proveedor_status": {"available": True, "provider": provider.name},
        "frames_index": str(experimental_frames_root(data_dir) / case_id / "index.json"),
        "n_frames": plan.get("n_frames"),
        "duration_s": plan.get("duration_s"),
        "motion_summary": plan.get("motion_summary"),
        "findings_motion": plan.get("findings"),
        "loop_observation": plan.get("loop_observation"),
        "features": features,
        "multimodal_raw": multimodal_raw,
        "raw_text": result.get("raw_text"),
        "usage": result.get("usage"),
        "nota_ceguera": (
            "El proveedor no recibió carpeta TRUE/FALSE ni resultado TikTok. "
            "asserted_group_meta solo se usa en agregados posteriores."
        ),
    }
    assert default_thresholds() == before
    out = root / "analyses" / provider.name / f"{case_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    usage = result.get("usage") or {}
    elapsed = time.monotonic() - started
    log.info(
        "✓ %s listo en %.1fs | frames_enviados=%s tokens=%s usd≈%s | quieto=%.2fs slideshow=%s",
        path.name,
        elapsed,
        usage.get("frames_sent"),
        usage.get("total_tokens"),
        usage.get("usd_estimado"),
        float(features.get("tramo_quieto_max_s") or 0),
        features.get("slideshow"),
    )
    return payload


def _normalize_features(raw: dict | None, plan: dict) -> dict:
    raw = raw or {}
    motion = plan.get("motion_summary") or {}
    duration = float(plan.get("duration_s") or 0) or 1.0
    quiet = raw.get("tramo_quieto_max_s")
    if quiet is None:
        quiet = motion.get("longest_low_variation_s") or 0
    real = raw.get("duracion_dinamica_s")
    if real is None:
        real = motion.get("real_motion_s") or 0
    out = {key: raw.get(key) for key in FEATURE_BOOLS}
    out["presentacion_reloj"] = raw.get("presentacion_reloj")
    out["movimiento_humano_nivel"] = raw.get("movimiento_humano_nivel")
    out["movimiento_producto_nivel"] = raw.get("movimiento_producto_nivel")
    out["tipo_transiciones"] = raw.get("tipo_transiciones")
    out["segmentos_fotografia_count"] = raw.get("segmentos_fotografia_count")
    out["duracion_estaticos_total_s"] = raw.get("duracion_estaticos_total_s")
    out["caracteristicas_recurrentes"] = raw.get("caracteristicas_recurrentes") or []
    out["duracion_dinamica_s"] = round(float(real), 3)
    prop = raw.get("proporcion_dinamica")
    out["proporcion_dinamica"] = round(float(prop) if prop is not None else float(real) / duration, 4)
    out["tramo_quieto_max_s"] = round(float(quiet), 3)
    out["riesgo_tecnico"] = motion.get("risk_score")
    out["gravedad_tecnica"] = motion.get("technical_severity_peak")
    out["confianza_global"] = raw.get("confianza_global") if raw.get("confianza_global") is not None else 0.7
    out["hallazgos"] = raw.get("hallazgos") or []
    return out


def _group_profile(rows: list[dict]) -> dict:
    bool_rates = {}
    for key in FEATURE_BOOLS:
        values = [row["features"].get(key) for row in rows if row.get("features")]
        known = [v for v in values if v is not None]
        bool_rates[key] = {
            "n": len(known),
            "tasa": round(sum(1 for v in known if v) / len(known), 4) if known else None,
        }
    recurrent: dict[str, int] = {}
    for row in rows:
        for item in (row.get("features") or {}).get("caracteristicas_recurrentes") or []:
            recurrent[str(item)] = recurrent.get(str(item), 0) + 1
    continuous = {}
    for key in ("tramo_quieto_max_s", "duracion_dinamica_s", "proporcion_dinamica", "duracion_estaticos_total_s"):
        vals = []
        for row in rows:
            value = (row.get("features") or {}).get(key)
            if value is not None:
                try:
                    vals.append(float(value))
                except (TypeError, ValueError):
                    pass
        continuous[key] = {
            "n": len(vals),
            "media": round(sum(vals) / len(vals), 4) if vals else None,
        }
    return {
        "n": len(rows),
        "tasas_booleanas": bool_rates,
        "medias": continuous,
        "caracteristicas_recurrentes_conteo": dict(sorted(recurrent.items(), key=lambda x: -x[1])),
    }


def run_phase1_true_openai(*, data_dir: Path | None = None, provider=None) -> dict:
    require_openai(multimodal=True) if provider is None else None
    write_phase0()
    true_dir = PROJECT_ROOT / "TRUE" / "True"
    paths = sorted(true_dir.glob("*.mp4"))
    total = len(paths)
    log.info("===== Fase 1: %s videos TRUE con OpenAI =====", total)
    results = []
    special = None
    for index, path in enumerate(paths, start=1):
        log.info("Fase 1 [%s/%s] %s", index, total, path.name)
        analysis = analyze_one_ia(
            path,
            path.stem,
            provider_name="openai",
            asserted_group="aprobado_afirmado",
            data_dir=data_dir,
            provider=provider,
        )
        entry = {"archivo": path.name, "case_id": path.stem, "analisis": analysis}
        if path.name == FP_CANDIDATE:
            special = {
                "archivo": path.name,
                "nota": (
                    "Contrastar hallazgos IA vs riesgo técnico 2.0.0 (~46.95) y "
                    "tramo quieto ~1.878 s. El modelo no recibió esa etiqueta."
                ),
                "features": analysis.get("features"),
                "motion_summary": analysis.get("motion_summary"),
            }
            entry["caso_especial_87a922"] = special
            log.info("  (caso especial 87a922: riesgo técnico=%s)", (analysis.get("motion_summary") or {}).get("risk_score"))
        results.append(entry)
    profile_rows = [{"features": item["analisis"]["features"]} for item in results]
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "fase": 1,
        "proveedor": "openai",
        "nota": "13 TRUE con OpenAI multimodal. Sin carpeta ni resultado en el prompt.",
        "caso_especial_87a922": special,
        "perfil_grupo": _group_profile(profile_rows),
        "resultados": results,
    }
    (EVAL_DIR / "marco21_ia_perfil_aprobados.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_ia_perfil_aprobados.md").write_text(
        _render_profile_md("Perfil visual IA — videos afirmados aprobados (TRUE)", payload),
        encoding="utf-8",
    )
    log.info("Fase 1 terminada. Perfil escrito en evaluacion/marco21_ia_perfil_aprobados.*")
    return payload


def run_phase2_false_openai(*, data_dir: Path | None = None, provider=None) -> dict:
    require_openai(multimodal=True) if provider is None else None
    registry = build_penalty_registry()
    available = [case for case in registry["casos"] if case["estado"] == "disponible"]
    missing = [case for case in registry["casos"] if case["estado"] != "disponible"]
    log.info(
        "===== Fase 2: %s FALSE con MP4 (+ %s sin fuente) =====",
        len(available),
        len(missing),
    )
    results = []
    done = 0
    for case in registry["casos"]:
        if case["estado"] != "disponible" or not case.get("ruta_relativa"):
            log.info("Fase 2 skip sin_video_fuente id=%s", case["id_tiktok"])
            results.append(
                {
                    "id_tiktok": case["id_tiktok"],
                    "estado": "sin_video_fuente",
                    "analisis": None,
                }
            )
            continue
        done += 1
        path = PROJECT_ROOT / case["ruta_relativa"]
        log.info("Fase 2 [%s/%s] %s (%s)", done, len(available), case["id_tiktok"], case.get("producto"))
        analysis = analyze_one_ia(
            path,
            case["id_tiktok"],
            provider_name="openai",
            asserted_group="penalizado_afirmado",
            data_dir=data_dir,
            provider=provider,
        )
        hallazgos = (analysis.get("features") or {}).get("hallazgos") or []
        raw_feats = dict(analysis.get("features") or {})
        # Conservar hallazgos en el raw estructurado
        raw_feats["hallazgos"] = hallazgos
        duration = None
        try:
            duration = float((analysis.get("motion_summary") or {}).get("duration_s") or 0) or None
        except (TypeError, ValueError):
            duration = None
        structured = structured_from_raw(raw_feats, duration_s=duration)
        # Segmentos de fenómenos still-like (no infracción; solo inventario)
        problematic = []
        for seg in structured.get("segmentos") or []:
            tipo = seg.get("tipo_visual")
            if tipo in {"foto_estatica", "diapositiva", "video_congelado", "zoom_sobre_foto"}:
                problematic.append(seg)
            elif segment_matches_fenomeno(seg, "plano_real_poco_movimiento"):
                problematic.append(seg)
        legacy_n = legacy_problematic_filter_count(hallazgos if isinstance(hallazgos, list) else [])
        log.info(
            "  segmentos fenómeno still-like=%s (legacy vocabulario=%s) inconsistencias=%s [%s]",
            len(problematic),
            legacy_n,
            len(structured.get("inconsistencias_modelo") or []),
            EXPERIMENTAL_VERSION_V211,
        )
        results.append(
            {
                "id_tiktok": case["id_tiktok"],
                "estado": "analizado",
                "segmentos_problematicos": problematic,
                "segmentos_estructurados_v211": structured,
                "legacy_filtro_vocabulario_n": legacy_n,
                "analisis": analysis,
            }
        )
    analyzed = [item for item in results if item.get("analisis")]
    profile_rows = [{"features": item["analisis"]["features"]} for item in analyzed]
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "fase": 2,
        "proveedor": "openai",
        "nota": "5 FALSE disponibles con el mismo OpenAI/prompt/schema. 2 sin fuente = N/A.",
        "perfil_grupo": _group_profile(profile_rows),
        "resultados": results,
    }
    (EVAL_DIR / "marco21_ia_perfil_penalizados.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (EVAL_DIR / "marco21_ia_perfil_penalizados.md").write_text(
        _render_profile_md("Perfil visual IA — videos afirmados penalizados (FALSE)", payload),
        encoding="utf-8",
    )
    log.info("Fase 2 terminada. Perfil escrito en evaluacion/marco21_ia_perfil_penalizados.*")
    return payload


def _render_profile_md(title: str, payload: dict) -> str:
    profile = payload.get("perfil_grupo") or {}
    lines = [
        f"# {title}",
        "",
        payload.get("nota") or "",
        "",
        f"n={profile.get('n')}. Proveedor: {payload.get('proveedor')}.",
        "",
        "## Tasas booleanas",
        "",
        "| Característica | Tasa | n |",
        "|---|---:|---:|",
    ]
    for key, item in (profile.get("tasas_booleanas") or {}).items():
        lines.append(f"| {key} | {item.get('tasa')} | {item.get('n')} |")
    lines.extend(["", "## Medias", "", "| Métrica | Media | n |", "|---|---:|---:|"])
    for key, item in (profile.get("medias") or {}).items():
        lines.append(f"| {key} | {item.get('media')} | {item.get('n')} |")
    lines.extend(["", "## Características recurrentes", ""])
    recurrent = profile.get("caracteristicas_recurrentes_conteo") or {}
    if not recurrent:
        lines.append("Ninguna reportada por la IA.")
    for name, count in recurrent.items():
        lines.append(f"- {name}: {count}")
    lines.append("")
    return "\n".join(lines)
