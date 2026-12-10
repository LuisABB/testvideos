"""Auditoría offline de discrepancias OpenAI vs Claude (Marco 2.1). Sin llamadas API."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import PROJECT_ROOT, default_thresholds
from app.dataset_eval import EVAL_DIR
from app.penalty_cases import EXPERIMENTAL_VERSION, build_penalty_registry
from app.version import DETECTOR_VERSION

PENALIZED = [
    "7696010953292303637",
    "7694527491192540436",
    "7688988842359049492",
    "7687468644309208341",
    "7684497442854718740",
]
SPECIAL_TRUE = "87a92295413dc441eff85a33f4ef617f"
OUT_DIR = EVAL_DIR / "marco21_ia_auditoria_visual"


def load_analysis(provider: str, case_id: str) -> dict:
    path = PROJECT_ROOT / "data" / "experimental" / "ia" / "analyses" / provider / f"{case_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_index(case_id: str) -> dict:
    path = PROJECT_ROOT / "data" / "experimental" / "frames" / case_id / "index.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def nearest_frame(index: dict, t: float | None) -> dict | None:
    frames = index.get("frames") or []
    if not frames or t is None:
        return None
    try:
        target = float(t)
    except (TypeError, ValueError):
        return None
    return min(frames, key=lambda f: abs(float(f["t"]) - target))


def copy_evidence(case_id: str, stamps: list[tuple[float, str]], index: dict) -> list[dict]:
    dest = OUT_DIR / case_id
    dest.mkdir(parents=True, exist_ok=True)
    saved = []
    used = set()
    for t, label in stamps:
        frame = nearest_frame(index, t)
        if not frame:
            continue
        src = Path(frame["path"])
        if not src.is_file():
            continue
        key = round(float(frame["t"]), 3)
        if key in used:
            continue
        used.add(key)
        name = f"t{key:06.3f}_{label[:40].replace(' ', '_').replace('/', '-')}.jpg"
        name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in name)
        target = dest / name
        shutil.copy2(src, target)
        saved.append({"t": key, "label": label, "path": str(target.relative_to(PROJECT_ROOT)), "source": str(src)})
    return saved


def extract_fields(analysis: dict) -> dict:
    raw = analysis.get("multimodal_raw") or {}
    feat = analysis.get("features") or {}
    halls = feat.get("hallazgos") or raw.get("hallazgos") or []
    bool_keys = [
        "persona_real",
        "producto_fisico",
        "persona_se_mueve",
        "producto_se_mueve",
        "interaccion_persona_producto",
        "solo_movimiento_camara",
        "fondo_estatico",
        "fondo_cambia",
        "usa_fotografias",
        "slideshow",
        "imagenes_repetidas",
        "loops",
        "congelamientos_prolongados",
        "fotos_pantalla_completa",
        "zoom_artificial",
        "transiciones_simulan_movimiento",
        "movimiento_real",
        "movimiento_artificial",
    ]
    answered = {k: raw.get(k) for k in bool_keys if k in raw}
    unanswered = [k for k in bool_keys if k not in raw or raw.get(k) is None]
    # Phenomena split (from model fields + hallazgo text)
    text_blob = " ".join(
        [
            str(raw.get("presentacion_reloj") or ""),
            " ".join(str(h.get("descripcion_visual") or "") for h in halls),
            " ".join(str(h.get("caracteristica") or "") for h in halls),
        ]
    ).lower()
    phenomena = {
        "fotografia_fija_o_insertada": raw.get("usa_fotografias") is True
        or raw.get("fotos_pantalla_completa") is True
        or any(tok in text_blob for tok in ("fotografía", "fotografia", "imagen fija", "estática", "estatica")),
        "presentacion_varias_fotos_o_diapositivas": raw.get("slideshow") is True
        or "slideshow" in text_blob
        or "diapositiv" in text_blob
        or "secuencia de fotograf" in text_blob,
        "congelamiento_fotograma_video": raw.get("congelamientos_prolongados") is True
        or "congel" in text_blob,
        "plano_real_poco_movimiento": (
            raw.get("movimiento_real") is True
            and (raw.get("slideshow") is False or raw.get("slideshow") is None)
            and any(tok in text_blob for tok in ("leve", "casi quieto", "poco movimiento", "quieto"))
        ),
        "movimiento_camara": raw.get("solo_movimiento_camara") is True
        or "encuadre" in text_blob
        or "paneo" in text_blob
        or "zoom" in text_blob,
        "movimiento_fondo": raw.get("fondo_cambia") is True,
        "movimiento_persona": raw.get("persona_se_mueve") is True,
        "movimiento_reloj": raw.get("producto_se_mueve") is True,
        "interaccion_persona_reloj": raw.get("interaccion_persona_producto") is True,
    }
    return {
        "presentacion_reloj": raw.get("presentacion_reloj"),
        "bools": answered,
        "unanswered_or_null": unanswered,
        "niveles": {
            "humano": raw.get("movimiento_humano_nivel"),
            "producto": raw.get("movimiento_producto_nivel"),
        },
        "metricas": {
            "tramo_quieto_max_s": feat.get("tramo_quieto_max_s"),
            "duracion_dinamica_s": feat.get("duracion_dinamica_s") or raw.get("duracion_dinamica_s"),
            "segmentos_fotografia_count": raw.get("segmentos_fotografia_count"),
            "confianza_global": raw.get("confianza_global"),
        },
        "hallazgos": [
            {
                "inicio": h.get("timestamp_inicio"),
                "fin": h.get("timestamp_fin"),
                "caracteristica": h.get("caracteristica"),
                "descripcion": h.get("descripcion_visual"),
                "evidencia": h.get("evidencia"),
                "relacion_still_frame": h.get("relacion_still_frame"),
            }
            for h in halls
        ],
        "phenomena": phenomena,
        "raw_text": analysis.get("raw_text") or "",
        "raw_json": raw,
        "repair_mode": raw.get("repair_mode"),
        "parse_error": raw.get("parse_error"),
        "features_legacy_slideshow": feat.get("slideshow"),
    }


def sampling_audit(case_id: str) -> dict:
    index = load_index(case_id)
    frames = index.get("frames") or []
    seqs = index.get("secuencias") or []
    sent = 0
    window_detail = []
    for window in seqs[:12]:
        chunk = (window.get("frames") or [])[:6]
        sent += len(chunk)
        window_detail.append(
            {
                "inicio": window.get("timestamp_inicio"),
                "fin": window.get("timestamp_fin"),
                "motivo": window.get("motivo"),
                "n_enviados": len(chunk),
                "timestamps": [f.get("t") for f in chunk],
            }
        )
    ts = [float(f["t"]) for f in frames]
    gaps = [round(ts[i + 1] - ts[i], 3) for i in range(len(ts) - 1)] if len(ts) > 1 else []
    return {
        "n_frames_index": len(frames),
        "duration_s": index.get("duration_s"),
        "base_fps": index.get("base_fps"),
        "n_secuencias_totales": len(seqs),
        "ventanas_enviadas_max": min(12, len(seqs)),
        "frames_aprox_enviados": sent,
        "primer_t": ts[0] if ts else None,
        "ultimo_t": ts[-1] if ts else None,
        "gap_mediano": sorted(gaps)[len(gaps) // 2] if gaps else None,
        "gap_max": max(gaps) if gaps else None,
        "orden_cronologico": all(ts[i] <= ts[i + 1] for i in range(len(ts) - 1)),
        "ventanas": window_detail,
        "cobertura_temporal": (
            f"{sent} JPEG en hasta 12 ventanas sobre {index.get('duration_s')} s; "
            f"índice local tiene {len(frames)} marcas (~2 FPS + densificación)."
        ),
    }


def registry_meta(case_id: str) -> dict:
    for case in build_penalty_registry()["casos"]:
        if case["id_tiktok"] == case_id:
            return {
                "resultado_moderacion_registrado": "penalizado_afirmado_por_usuario",
                "procedencia": case.get("procedencia") or "indicado por el usuario",
                "nivel_evidencia": case.get("nivel_evidencia"),
                "producto": case.get("producto"),
                "descripcion_aviso": case.get("descripcion_aviso"),
                "penalizacion_puntos": case.get("penalizacion_puntos"),
                "mp4_local": case.get("mp4_local"),
            }
    return {
        "resultado_moderacion_registrado": "aprobado_afirmado_carpeta_TRUE",
        "procedencia": "etiqueta de carpeta TRUE (no dictamen TikTok verificable en repo)",
        "nivel_evidencia": "afirmado_por_usuario",
    }


def build_video_report(case_id: str, group: str) -> dict:
    openai = load_analysis("openai", case_id)
    claude = load_analysis("claude", case_id)
    index = load_index(case_id)
    o = extract_fields(openai)
    c = extract_fields(claude)
    stamps: list[tuple[float, str]] = []
    for provider, payload in (("openai", o), ("claude", c)):
        for h in payload["hallazgos"]:
            if h.get("inicio") is not None:
                stamps.append((float(h["inicio"]), f"{provider}_{h.get('caracteristica') or 'hallazgo'}"))
            if h.get("fin") is not None:
                stamps.append((float(h["fin"]), f"{provider}_fin"))
    # motion findings
    for finding in openai.get("findings_motion") or []:
        if finding.get("start_s") is not None:
            stamps.append((float(finding["start_s"]), f"opencv_{finding.get('type')}"))
    evidence = copy_evidence(case_id, stamps[:24], index)
    diffs = []
    for key in sorted(set(o["bools"]) | set(c["bools"])):
        ov = o["bools"].get(key)
        cv = c["bools"].get(key)
        if ov != cv:
            diffs.append({"campo": key, "openai": ov, "claude": cv})
    conclusion = _technical_conclusion(case_id, group, o, c, diffs)
    return {
        "id": case_id,
        "grupo_meta": group,
        "moderacion": registry_meta(case_id),
        "muestreo": sampling_audit(case_id),
        "openai": {
            "hallazgos": o["hallazgos"],
            "bools": o["bools"],
            "unanswered_or_null": o["unanswered_or_null"],
            "phenomena": o["phenomena"],
            "presentacion": o["presentacion_reloj"],
            "metricas": o["metricas"],
            "niveles": o["niveles"],
            "repair_mode": o["repair_mode"],
            "parse_error": o["parse_error"],
            "raw_text_len": len(o["raw_text"]),
            "raw_text_excerpt": o["raw_text"][:1200],
            "raw_json_excerpt": {
                k: o["raw_json"].get(k)
                for k in (
                    "presentacion_reloj",
                    "slideshow",
                    "usa_fotografias",
                    "congelamientos_prolongados",
                    "fotos_pantalla_completa",
                    "persona_se_mueve",
                    "producto_se_mueve",
                    "movimiento_real",
                    "segmentos_fotografia_count",
                    "confianza_global",
                )
            },
        },
        "claude": {
            "hallazgos": c["hallazgos"],
            "bools": c["bools"],
            "unanswered_or_null": c["unanswered_or_null"],
            "phenomena": c["phenomena"],
            "presentacion": c["presentacion_reloj"],
            "metricas": c["metricas"],
            "niveles": c["niveles"],
            "repair_mode": c["repair_mode"],
            "parse_error": c["parse_error"],
            "raw_text_len": len(c["raw_text"]),
            "raw_text_excerpt": c["raw_text"][:1200],
            "raw_json_excerpt": {
                k: c["raw_json"].get(k)
                for k in (
                    "presentacion_reloj",
                    "slideshow",
                    "usa_fotografias",
                    "congelamientos_prolongados",
                    "fotos_pantalla_completa",
                    "persona_se_mueve",
                    "producto_se_mueve",
                    "movimiento_real",
                    "segmentos_fotografia_count",
                    "confianza_global",
                )
            },
        },
        "diferencias_bool": diffs,
        "evidencia_visual": evidence,
        "conclusion_tecnica": conclusion,
        "limitaciones": [
            "No se rellamó a los modelos; solo respuestas guardadas.",
            "La etiqueta TRUE/FALSE es afirmación de usuario, no dictamen TikTok verificable en repo.",
            "Las capturas son el JPEG más cercano al timestamp declarado por el modelo.",
            "OpenAI usa etiquetas libres en hallazgos.caracteristica; el filtro Fase2 de 'problemáticos' no las reconoce.",
        ],
    }


def _technical_conclusion(case_id: str, group: str, o: dict, c: dict, diffs: list) -> str:
    parts = []
    if group.startswith("penalizado"):
        if o["bools"].get("slideshow") is False and c["bools"].get("slideshow") is True:
            parts.append(
                "Discrepancia fuerte en slideshow: OpenAI=false, Claude=true. "
                "OpenAI describe cortes/acercamientos; Claude describe fotografías de producto."
            )
        if o["phenomena"].get("fotografia_fija_o_insertada") and not c["phenomena"].get("fotografia_fija_o_insertada"):
            parts.append("OpenAI sugiere imagen fija en texto; Claude no.")
        if c["phenomena"].get("fotografia_fija_o_insertada") and not o["bools"].get("usa_fotografias"):
            parts.append(
                "Claude afirma fotos/slideshow; OpenAI niega usa_fotografias/slideshow. "
                "Falsos negativos de OpenAI en flags booleanos, no ausencia total de hallazgos."
            )
        parts.append(
            f"OpenAI reportó {len(o['hallazgos'])} hallazgos narrativos pero 0 'segmentos problemáticos' "
            "porque caracteristica no usa el vocabulario del filtro (usa_fotografias/slideshow/...)."
        )
    if case_id == SPECIAL_TRUE:
        motion = "Marco 2.0.0 midió tramo quieto ~1.88 s y riesgo técnico 46.95 (revisar)."
        parts.append(motion)
        parts.append(
            f"OpenAI slideshow={o['bools'].get('slideshow')}; Claude slideshow={c['bools'].get('slideshow')}. "
            "Claude describe fotos de producto + persona; OpenAI describe cambios de plano/interacción. "
            "No se usa la carpeta TRUE como prueba de aceptación TikTok."
        )
    if not parts:
        parts.append(f"{len(diffs)} campos booleanos en desacuerdo entre proveedores.")
    return " ".join(parts)


def true_group_summary() -> dict:
    rows = []
    for path in sorted((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4")):
        cid = path.stem
        o = extract_fields(load_analysis("openai", cid))
        c = extract_fields(load_analysis("claude", cid))
        rows.append(
            {
                "id": cid,
                "openai_slideshow": o["bools"].get("slideshow"),
                "claude_slideshow": c["bools"].get("slideshow"),
                "openai_usa_fotos": o["bools"].get("usa_fotografias"),
                "claude_usa_fotos": c["bools"].get("usa_fotografias"),
                "openai_persona_mueve": o["bools"].get("persona_se_mueve"),
                "claude_persona_mueve": c["bools"].get("persona_se_mueve"),
                "openai_quieto": o["metricas"].get("tramo_quieto_max_s"),
                "claude_quieto": c["metricas"].get("tramo_quieto_max_s"),
            }
        )
    return {"n": len(rows), "videos": rows}


def render_markdown(pen_reports: list[dict], true_summary: dict, special: dict) -> str:
    lines = [
        "# Auditoría de discrepancias visuales — Marco 2.1.0-exp",
        "",
        f"Detector producción: {DETECTOR_VERSION}. Experimental: {EXPERIMENTAL_VERSION}.",
        "",
        "**Sin nuevas llamadas a OpenAI/Claude.** Solo respuestas y frames ya guardados.",
        "",
        "## Causa raíz (falsos negativos y discrepancias)",
        "",
        "1. **OpenAI niega flags still-frame** (`slideshow=false`, `usa_fotografias=false`) incluso cuando su propia narrativa habla de planos de producto, cortes y montajes; Claude marca `slideshow/usa_fotografias=true` en la mayoría.",
        "2. **Falsos negativos de “segmentos problemáticos”**: el contador de Fase 2 exige `caracteristica` ∈ {usa_fotografias, slideshow, …} o la palabra “foto/estatic” en descripción. OpenAI pone etiquetas libres (`Acercamiento`, `Corte y giro…`) → **0 matches** pese a tener 7–10 hallazgos.",
        "3. **Prompt/schema insuficientes**: un solo booleano `slideshow` mezcla fotografía fija, diapositivas, freeze y plano quieto. Los modelos lo interpretan distinto.",
        "4. **Sesgo de OpenAI hacia “movimiento real”**: interpreta zoom/corte/cambio de encuadre como dinámica; Claude etiqueta catálogo estático.",
        "5. **Muestreo no es la causa principal**: ~2 FPS + densificación, hasta 12 ventanas / ~72 JPEG sobre ~15 s, orden cronológico conservado. Representa bien la línea temporal; el desacuerdo es interpretativo.",
        "6. **Parser actual**: en esta corrida `repair_mode=full` y `parse_error` ausente para estos 5+TRUE; no se pierden JSON enteros. El problema no es parse vacío como en la corrida anterior.",
        "",
        "## Muestreo (ejemplo 7684497442854718740)",
        "",
    ]
    sample = pen_reports[-1]["muestreo"] if pen_reports else {}
    lines.extend(
        [
            f"- Frames en índice: {sample.get('n_frames_index')}",
            f"- Duración: {sample.get('duration_s')} s · base_fps={sample.get('base_fps')}",
            f"- Secuencias totales: {sample.get('n_secuencias_totales')} · ventanas enviadas ≤12 · frames enviados ≈{sample.get('frames_aprox_enviados')}",
            f"- Orden cronológico: {sample.get('orden_cronologico')} · gap mediano={sample.get('gap_mediano')} · gap max={sample.get('gap_max')}",
            f"- {sample.get('cobertura_temporal')}",
            "",
            "Las ventanas 13+ del índice **no** se envían (tope 12). En videos densos (~87 marcas) se omiten ~15 JPEG del final relativo al índice, pero los ~15 s siguen cubiertos por el muestreo 2 FPS en las primeras ventanas.",
            "",
            "## Videos penalizados (afirmados por usuario)",
            "",
        ]
    )
    for report in pen_reports:
        lines.extend(_render_one(report))
    lines.extend(["## Grupo TRUE (afirmado carpeta)", "", f"n={true_summary['n']}.", ""])
    lines.append("| ID | OA slideshow | CL slideshow | OA fotos | CL fotos | OA persona_mueve | CL persona_mueve |")
    lines.append("|---|---|---|---|---|---|---|")
    for row in true_summary["videos"]:
        lines.append(
            f"| `{row['id'][:12]}…` | {row['openai_slideshow']} | {row['claude_slideshow']} | "
            f"{row['openai_usa_fotos']} | {row['claude_usa_fotos']} | "
            f"{row['openai_persona_mueve']} | {row['claude_persona_mueve']} |"
        )
    lines.extend(["", f"### Caso especial `{SPECIAL_TRUE}`", ""])
    lines.extend(_render_one(special))
    lines.extend(
        [
            "## Separación de fenómenos (no usar slideshow como cajón)",
            "",
            "| Fenómeno | Definición operativa |",
            "|---|---|",
            "| Fotografía fija / imagen insertada | Imagen sin microvariación de sujeto; catálogo |",
            "| Presentación / diapositivas | Varias fotos o planos quietos separados por cortes |",
            "| Congelamiento de fotograma | Mismo frame de video sostenido |",
            "| Plano real con poco movimiento | Persona/producto reales, movimiento mínimo |",
            "| Movimiento de cámara | Paneo/zoom/encuadre sin mover el reloj |",
            "| Movimiento del fondo | Fondo cambia independientemente |",
            "| Movimiento de persona | Gestos/cuerpo |",
            "| Movimiento del reloj | Producto se desplaza/gira físicamente |",
            "| Interacción persona–reloj | Mano ajusta/señala/lleva el reloj |",
            "",
            "OpenAI y Claude **no** usan consistentemente estas categorías; por eso `slideshow` choca.",
            "",
        ]
    )
    return "\n".join(lines)


def _render_one(report: dict) -> list[str]:
    mod = report["moderacion"]
    lines = [
        f"### `{report['id']}`",
        "",
        f"- Grupo meta: {report['grupo_meta']}",
        f"- Moderación registrada: {mod.get('resultado_moderacion_registrado')} (procedencia: {mod.get('procedencia')}; evidencia: {mod.get('nivel_evidencia')})",
        f"- Producto/aviso: {mod.get('producto')} — {mod.get('descripcion_aviso')}",
        "",
        "#### OpenAI",
        "",
        f"- Presentación: {report['openai']['presentacion']}",
        f"- Bools: `{json.dumps(report['openai']['bools'], ensure_ascii=False)}`",
        f"- Null/ausentes: {', '.join(report['openai']['unanswered_or_null']) or '—'}",
        f"- Fenómenos (heurística sobre respuesta): `{json.dumps(report['openai']['phenomena'], ensure_ascii=False)}`",
        f"- repair_mode={report['openai']['repair_mode']} parse_error={report['openai']['parse_error']} raw_text_len={report['openai']['raw_text_len']}",
        "",
        "JSON extracto:",
        "",
        "```json",
        json.dumps(report["openai"]["raw_json_excerpt"], ensure_ascii=False, indent=2),
        "```",
        "",
        "Texto original (excerpt):",
        "",
        "```",
        report["openai"]["raw_text_excerpt"],
        "```",
        "",
        "Hallazgos:",
        "",
    ]
    for h in report["openai"]["hallazgos"]:
        lines.append(
            f"- {h.get('inicio')}–{h.get('fin')} s · **{h.get('caracteristica')}**: {h.get('descripcion')}"
        )
    lines.extend(
        [
            "",
            "#### Claude",
            "",
            f"- Presentación: {report['claude']['presentacion']}",
            f"- Bools: `{json.dumps(report['claude']['bools'], ensure_ascii=False)}`",
            f"- Null/ausentes: {', '.join(report['claude']['unanswered_or_null']) or '—'}",
            f"- Fenómenos: `{json.dumps(report['claude']['phenomena'], ensure_ascii=False)}`",
            f"- repair_mode={report['claude']['repair_mode']} parse_error={report['claude']['parse_error']} raw_text_len={report['claude']['raw_text_len']}",
            "",
            "```json",
            json.dumps(report["claude"]["raw_json_excerpt"], ensure_ascii=False, indent=2),
            "```",
            "",
            "```",
            report["claude"]["raw_text_excerpt"],
            "```",
            "",
            "Hallazgos:",
            "",
        ]
    )
    for h in report["claude"]["hallazgos"]:
        lines.append(
            f"- {h.get('inicio')}–{h.get('fin')} s · **{h.get('caracteristica')}**: {h.get('descripcion')}"
        )
    lines.extend(["", "#### Diferencias booleanas", ""])
    if not report["diferencias_bool"]:
        lines.append("Ninguna en campos contestados por ambos.")
    for d in report["diferencias_bool"]:
        lines.append(f"- `{d['campo']}`: OpenAI={d['openai']} · Claude={d['claude']}")
    lines.extend(["", "#### Evidencia visual (JPEG locales)", ""])
    for ev in report["evidencia_visual"]:
        lines.append(f"- t={ev['t']}s · {ev['label']} · `{ev['path']}`")
    lines.extend(
        [
            "",
            f"**Conclusión técnica:** {report['conclusion_tecnica']}",
            "",
            "Limitaciones: " + "; ".join(report["limitaciones"]),
            "",
        ]
    )
    return lines


def main() -> None:
    before = default_thresholds()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pen_reports = [build_video_report(cid, "penalizado_afirmado") for cid in PENALIZED]
    special = build_video_report(SPECIAL_TRUE, "aprobado_afirmado")
    true_summary = true_group_summary()
    payload = {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "penalizados": pen_reports,
        "true_summary": true_summary,
        "caso_87a922": special,
        "nota": "Auditoría offline. No declara infracción ni seguridad TikTok.",
    }
    (EVAL_DIR / "marco21_ia_auditoria_discrepancias.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md = render_markdown(pen_reports, true_summary, special)
    (EVAL_DIR / "marco21_ia_auditoria_discrepancias.md").write_text(md, encoding="utf-8")
    assert default_thresholds() == before
    print("OK", EVAL_DIR / "marco21_ia_auditoria_discrepancias.md")
    print("Evidencia", OUT_DIR)


if __name__ == "__main__":
    main()
