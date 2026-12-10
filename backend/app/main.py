"""API local de Marco. Las claves no se aceptan por aquí: viven en el entorno."""

from __future__ import annotations

import csv
import hashlib
import json
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.acceptance_registry import apply_tiktok_result, audit_records, predictor_status
from app.audio import music_status, transcription_status
from app.config import default_thresholds, get_settings
from app.dataset_eval import EVAL_DIR, LABEL_NOTE
from app.db import get_thresholds, init_db, save_thresholds
from app.media import ensure_decodable, load_thumbnails, make_thumbnails, probe
from app.motion import VideoError
from app.ocr import ocr_status
from app.policy import load_rules
from app.report import compare_reports
from app.store import (
    add_reference,
    analysis_dir,
    create_analysis,
    delete_all,
    delete_reference,
    delete_video,
    get_analysis,
    get_reference,
    get_video,
    insert_video,
    latest_analysis,
    list_analyses,
    list_references,
    list_videos,
    now,
    reference_dir,
    update_analysis,
    video_dir,
)
from app.vision import vision_status

app = FastAPI(title="Marco", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_jobs: dict[str, threading.Thread] = {}
ALLOWED = {".mp4", ".mov", ".webm"}
IMAGES = {".jpg", ".jpeg", ".png", ".webp"}


@app.middleware("http")
async def local_token(request, call_next):
    token = get_settings().app_token
    if token and request.url.path.startswith("/api"):
        header = request.headers.get("authorization", "")
        if header != f"Bearer {token}":
            return JSONResponse({"detail": "Falta el token local configurado en APP_TOKEN."}, status_code=401)
    return await call_next(request)


@app.on_event("startup")
def startup() -> None:
    init_db()


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _public_analysis(row: dict | None) -> dict | None:
    if row is None:
        return None
    report = row.get("report")
    summary = None
    if report:
        summary = {
            "category": report["category"],
            "category_label": report["category_label"],
            "global_risk_score": report["global_risk_score"],
            "detector_confidence": report["detector_confidence"],
            "summary": report["summary"],
        }
    return {
        "id": row["id"],
        "video_id": row["video_id"],
        "status": row["status"],
        "progress": row["progress"],
        "stage": row["stage"],
        "error": row["error"],
        "created_at": row["created_at"],
        "finished_at": row["finished_at"],
        "summary": summary,
        "report": report,
        "moderation_outcome": row.get("moderation_outcome") or "pendiente",
        "moderation_note": row.get("moderation_note") or "",
        "moderation_updated_at": row.get("moderation_updated_at"),
    }


def _video_payload(video: dict) -> dict:
    analysis = latest_analysis(video["id"])
    thumbs = load_thumbnails(video_dir(video["id"]) / "thumbs")
    return {
        **{key: video[key] for key in video if key != "stored_name"},
        "has_audio": bool(video["has_audio"]),
        "file_url": f"/api/videos/{video['id']}/file",
        "thumbnails": [
            {"t": item["t"], "url": f"/api/videos/{video['id']}/thumbs/{item['file']}"} for item in thumbs
        ],
        "latest_analysis": _public_analysis(analysis),
    }


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "marco"}


@app.get("/api/settings")
def read_settings() -> dict:
    thresholds = get_thresholds()
    rules = load_rules()
    return {
        "thresholds": thresholds,
        "engines": {
            "ocr": ocr_status(),
            "transcription": transcription_status(bool(thresholds.get("allow_external_transcription"))),
            "vision": vision_status(bool(thresholds.get("allow_external_ai"))),
            "music": music_status(),
        },
        "privacy": (
            "El video se analiza en este equipo. No se envían fotogramas ni audio a un proveedor "
            "salvo que actives la opción y exista una clave en el entorno del servidor. "
            "La clave no se puede pegar en esta pantalla."
        ),
        "policy_note": rules["consulted_note"],
        "costs": (
            "OpenAI cobra aparte, por minuto de audio o por tokens de imagen, según el modelo. "
            "Consulta su tarifa vigente. Con los interruptores apagados el coste externo es cero."
        ),
    }


@app.put("/api/settings")
def write_settings(patch: dict) -> dict:
    ranges = {
        "sample_fps": (1, 12),
        "min_finding_s": (0.3, 10),
        "high_hold_s": (1, 20),
        "slideshow_min_hold_s": (0.3, 5),
        "w_hold": (0, 80),
        "w_ratio": (0, 80),
        "w_slideshow": (0, 80),
        "w_zoom": (0, 40),
        "w_black": (0, 40),
        "w_loop": (0, 40),
        "gw_visual": (0, 1),
        "gw_commercial": (0, 1),
        "gw_product": (0, 1),
        "gw_ai": (0, 1),
        "gw_audio": (0, 1),
    }
    clean = {}
    defaults = default_thresholds()
    for key, value in patch.items():
        if key not in defaults:
            continue
        if isinstance(defaults[key], bool):
            clean[key] = bool(value)
            continue
        if key in ranges:
            number = float(value)
            low, high = ranges[key]
            if not low <= number <= high:
                raise HTTPException(422, f"{key} debe estar entre {low} y {high}.")
            clean[key] = number
    return {"thresholds": save_thresholds(clean)}


@app.get("/api/policies")
def policies() -> dict:
    return load_rules()


@app.get("/api/videos")
def videos() -> dict:
    return {"videos": [_video_payload(item) for item in list_videos()]}


@app.get("/api/videos/{video_id}")
def video_detail(video_id: str) -> dict:
    video = get_video(video_id)
    if not video:
        raise HTTPException(404, "No está ese video.")
    return _video_payload(video)


@app.post("/api/videos")
async def upload_video(
    file: UploadFile = File(...),
    parent_id: str | None = Form(default=None),
) -> dict:
    settings = get_settings()
    filename = Path(file.filename or "video.mp4").name
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(415, "Solo se aceptan MP4, MOV y WebM.")
    if parent_id and not get_video(parent_id):
        raise HTTPException(404, "La versión anterior no existe.")
    video_id = _new_id()
    folder = video_dir(video_id)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"original{suffix}"
    digest = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as handle:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise HTTPException(413, f"El archivo supera {settings.max_upload_mb} MB.")
                digest.update(chunk)
                handle.write(chunk)
        meta = probe(target)
        if meta["duration_s"] > settings.max_duration_s:
            raise HTTPException(413, f"El video dura más de {settings.max_duration_s:.0f} s. Córtalo antes de analizarlo.")
        ensure_decodable(target)
        make_thumbnails(target, folder / "thumbs", meta["duration_s"])
    except HTTPException:
        if folder.exists():
            import shutil

            shutil.rmtree(folder, ignore_errors=True)
        raise
    except VideoError as exc:
        import shutil

        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, str(exc)) from exc
    record = {
        "id": video_id,
        "filename": filename,
        "stored_name": target.name,
        "parent_id": parent_id,
        "sha256": digest.hexdigest(),
        "created_at": now(),
        **meta,
        "has_audio": 1 if meta["has_audio"] else 0,
    }
    insert_video(record)
    return _video_payload(get_video(video_id))


@app.get("/api/videos/{video_id}/file")
def video_file(video_id: str):
    video = get_video(video_id)
    if not video:
        raise HTTPException(404, "No está ese video.")
    path = video_dir(video_id) / video["stored_name"]
    if not path.is_file():
        raise HTTPException(404, "Falta el archivo en disco.")
    return FileResponse(path, filename=video["filename"])


@app.get("/api/videos/{video_id}/thumbs/{name}")
def video_thumb(video_id: str, name: str):
    if "/" in name or ".." in name:
        raise HTTPException(404, "Miniatura no válida.")
    path = video_dir(video_id) / "thumbs" / name
    if not path.is_file():
        raise HTTPException(404, "No está esa miniatura.")
    return FileResponse(path)


@app.delete("/api/videos/{video_id}")
def remove_video(video_id: str) -> dict:
    if not delete_video(video_id):
        raise HTTPException(404, "No está ese video.")
    return {"deleted": video_id}


def _execute(video_id: str, analysis_id: str) -> None:
    video = get_video(video_id)
    if not video:
        update_analysis(analysis_id, status="error", error="El video ya no está.", progress=1, finished_at=now())
        return
    path = video_dir(video_id) / video["stored_name"]
    references = [(item["id"], reference_dir() / item["stored_name"]) for item in list_references()]

    def progress(fraction: float, stage: str) -> None:
        update_analysis(analysis_id, progress=round(fraction, 3), stage=stage)

    try:
        from app.pipeline_unified import run_unified_analysis

        # Flujo unificado experimental 2.1.1-exp + motor técnico 2.0.0.
        # Siempre crea un analysis_id nuevo; no reutiliza batch experimental.
        report = run_unified_analysis(
            video,
            analysis_id,
            path,
            references,
            analysis_dir(analysis_id) / "evidence",
            get_thresholds(),
            progress,
        )
        import json

        update_analysis(
            analysis_id,
            status="done",
            progress=1,
            stage="Listo",
            report_json=json.dumps(report, ensure_ascii=False),
            finished_at=now(),
        )
    except VideoError as exc:
        update_analysis(analysis_id, status="error", error=str(exc), progress=1, stage="Error", finished_at=now())
    except Exception as exc:  # noqa: BLE001 — se guarda el fallo para mostrarlo, sin inventar un informe
        update_analysis(
            analysis_id,
            status="error",
            error=f"El análisis se detuvo: {exc}",
            progress=1,
            stage="Error",
            finished_at=now(),
        )


@app.post("/api/videos/{video_id}/analyze")
def analyze(video_id: str) -> dict:
    if not get_video(video_id):
        raise HTTPException(404, "No está ese video.")
    analysis_id = _new_id()
    create_analysis(analysis_id, video_id)
    thread = threading.Thread(target=_execute, args=(video_id, analysis_id), daemon=True)
    _jobs[analysis_id] = thread
    thread.start()
    return {"analysis_id": analysis_id}


@app.get("/api/analyses/{analysis_id}")
def analysis_detail(analysis_id: str) -> dict:
    row = get_analysis(analysis_id)
    if not row:
        raise HTTPException(404, "No está ese análisis.")
    return _public_analysis(row)


@app.get("/api/analyses/{analysis_id}/evidence/{name}")
def evidence_file(analysis_id: str, name: str):
    if "/" in name or ".." in name:
        raise HTTPException(404, "Captura no válida.")
    path = analysis_dir(analysis_id) / "evidence" / name
    if not path.is_file():
        raise HTTPException(404, "No está esa captura.")
    return FileResponse(path)


@app.get("/api/analyses/{analysis_id}/compare/{other_id}")
def compare(analysis_id: str, other_id: str) -> dict:
    left = get_analysis(analysis_id)
    right = get_analysis(other_id)
    if not left or not right or not left.get("report") or not right.get("report"):
        raise HTTPException(404, "Hacen falta dos informes terminados.")
    return compare_reports(left["report"], right["report"])


@app.get("/api/history")
def history() -> dict:
    videos_by_id = {item["id"]: item for item in list_videos()}
    items = []
    for row in list_analyses():
        video = videos_by_id.get(row["video_id"])
        if not video:
            continue
        public = _public_analysis(row)
        report = row.get("report") or {}
        visual = (report.get("modules") or {}).get("visual") or {}
        items.append(
            {
                "analysis_id": row["id"],
                "video_id": row["video_id"],
                "filename": video["filename"],
                "parent_id": video["parent_id"],
                "created_at": row["created_at"],
                "status": row["status"],
                "summary": public["summary"],
                "moderation_outcome": public["moderation_outcome"],
                "moderation_note": public["moderation_note"],
                "detector_version": report.get("detector_version"),
                "pipeline_version": report.get("pipeline_version"),
                "global_risk_score": report.get("global_risk_score"),
                "global_average": report.get("global_average"),
                "visual_severity_peak": report.get("visual_severity_peak"),
                "detector_confidence": report.get("detector_confidence"),
                "real_motion_s": visual.get("real_motion_s"),
                "low_variation_s": visual.get("low_variation_s"),
                "longest_low_variation_s": visual.get("longest_low_variation_s"),
                "static_ratio": visual.get("static_ratio"),
                "repeated_frame_ratio": visual.get("repeated_frame_ratio"),
                "finding_count": len(report.get("findings") or []),
            }
        )
    frequent: dict[str, int] = {}
    for row in list_analyses():
        report = row.get("report")
        if not report:
            continue
        for finding in report["findings"]:
            if finding["severity"] == "info":
                continue
            frequent[finding["type"]] = frequent.get(finding["type"], 0) + 1
    ranking = sorted(frequent.items(), key=lambda item: item[1], reverse=True)[:6]
    return {
        "items": items,
        "frequent_risks": [{"type": key, "count": value} for key, value in ranking],
        "calibration_note": (
            "El resultado de moderación se anota a mano: sancionado, sin sanción conocida o pendiente. "
            "Marco no consulta a TikTok. Dos videos etiquetados no bastan para calibrar un predictor de sanciones; "
            "los umbrales se cambian en Ajustes cuando haya más casos."
        ),
    }


@app.put("/api/analyses/{analysis_id}/moderation")
def write_moderation(analysis_id: str, body: dict) -> dict:
    outcome = body.get("outcome")
    allowed = {"pendiente", "sancionado", "sin_sancion_conocida", "aceptado"}
    if outcome not in allowed:
        raise HTTPException(
            422,
            "El resultado se anota a mano: pendiente, sancionado, sin sanción conocida o aceptado.",
        )
    if get_analysis(analysis_id) is None:
        raise HTTPException(404, "No está ese análisis.")
    note = str(body.get("note") or "")[:500]
    update_analysis(
        analysis_id,
        moderation_outcome=outcome,
        moderation_note=note,
        moderation_updated_at=now(),
    )
    return _public_analysis(get_analysis(analysis_id))


@app.get("/api/dataset/evaluation")
def dataset_evaluation() -> dict:
    path = EVAL_DIR / "validation_results.json"
    if not path.is_file():
        raise HTTPException(
            404,
            "Todavía no hay una evaluación de TRUE/FALSE. Se genera en este equipo con backend/scripts/evaluar_dataset.py.",
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["nota_etiquetas"] = payload.get("nota_etiquetas") or LABEL_NOTE
    payload["produccion"] = (
        "Los umbrales de Ajustes no cambian al consultar esta página. "
        "La regla sombra solo se compara con el detector actual."
    )
    return payload


@app.get("/api/dataset/moderation")
def dataset_moderation() -> dict:
    path = EVAL_DIR / "moderacion_documentada.json"
    if not path.is_file():
        raise HTTPException(404, "No hay un resultado de moderación documentado.")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["separacion"] = (
        "El resultado de moderación no es el riesgo visual, ni la gravedad técnica, "
        "ni el riesgo global, ni la confianza de la medición."
    )
    return payload


@app.get("/api/dataset/loops")
def dataset_loops() -> dict:
    path = EVAL_DIR / "bucles_experimentales.csv"
    if not path.is_file():
        raise HTTPException(404, "Todavía no está la medición experimental de bucles.")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return {
        "nota": (
            "Medición en sombra. No cambia el riesgo de producción ni se ajustaron umbrales con este dataset. "
            "No predice sanciones."
        ),
        "videos": rows,
    }


@app.get("/api/dataset/acceptance")
def dataset_acceptance() -> dict:
    path = EVAL_DIR / "registro_moderacion.json"
    if not path.is_file():
        raise HTTPException(404, "Todavía no está el registro de moderación.")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["separacion"] = (
        "Las señales visuales, el riesgo heurístico y el resultado de TikTok son registros distintos. "
        "No hay una probabilidad de aceptación."
    )
    return payload


@app.put("/api/dataset/acceptance/{filename}")
def update_dataset_acceptance(filename: str, body: dict) -> dict:
    path = EVAL_DIR / "registro_moderacion.json"
    if Path(filename).name != filename or not path.is_file():
        raise HTTPException(404, "No está ese video en el registro.")
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload.get("registros") or []
    index = next((position for position, row in enumerate(records) if row.get("archivo") == filename), None)
    if index is None:
        raise HTTPException(404, "No está ese video en el registro.")
    try:
        records[index] = apply_tiktok_result(records[index], body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    status = predictor_status(records, independent_validation=False)
    updated = {
        "nota": payload.get("nota"),
        "estado_predictor": status,
        "auditoria": audit_records(records),
        "registros": records,
    }
    path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
    state_path = EVAL_DIR / "estado_predictor.json"
    state_path.write_text(json.dumps({"nota": payload.get("nota"), **status}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"registro": records[index], "estado_predictor": status}


@app.get("/api/dataset/audit")
def dataset_audit() -> dict:
    path = EVAL_DIR / "auditoria_resumen.json"
    if not path.is_file():
        raise HTTPException(404, "Todavía no está la auditoría por video.")
    return json.loads(path.read_text(encoding="utf-8"))


@app.post("/api/references")
async def upload_reference(file: UploadFile = File(...), label: str = Form(default="Reloj")) -> dict:
    suffix = Path(file.filename or "foto.jpg").suffix.lower()
    if suffix not in IMAGES:
        raise HTTPException(415, "La referencia tiene que ser JPG, PNG o WebP.")
    ref_id = _new_id()
    target = reference_dir() / f"{ref_id}{suffix}"
    size = 0
    with target.open("wb") as handle:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > 20 * 1024 * 1024:
                target.unlink(missing_ok=True)
                raise HTTPException(413, "La foto supera 20 MB.")
            handle.write(chunk)
    add_reference({"id": ref_id, "label": label.strip()[:80] or "Reloj", "stored_name": target.name, "created_at": now()})
    return _reference_payload(get_reference(ref_id))


def _reference_payload(record: dict) -> dict:
    return {
        "id": record["id"],
        "label": record["label"],
        "created_at": record["created_at"],
        "url": f"/api/references/{record['id']}/file",
    }


@app.get("/api/references")
def references() -> dict:
    return {"references": [_reference_payload(item) for item in list_references()]}


@app.get("/api/references/{ref_id}/file")
def reference_file(ref_id: str):
    record = get_reference(ref_id)
    if not record:
        raise HTTPException(404, "No está esa foto.")
    path = reference_dir() / record["stored_name"]
    if not path.is_file():
        raise HTTPException(404, "Falta el archivo.")
    return FileResponse(path)


@app.delete("/api/references/{ref_id}")
def remove_reference(ref_id: str) -> dict:
    if not delete_reference(ref_id):
        raise HTTPException(404, "No está esa foto.")
    return {"deleted": ref_id}


@app.delete("/api/data")
def remove_data() -> dict:
    delete_all()
    return {"deleted": True}


@app.get("/api/experimental/marco21")
def experimental_marco21_overview() -> dict:
    """Resumen de Marco 2.1. No sustituye el detector 2.0.0."""
    from app.marco21_report import list_experimental_cases
    from app.penalty_cases import EXPERIMENTAL_VERSION, build_penalty_registry

    registry = build_penalty_registry()
    files = {
        "casos": EVAL_DIR / "marco21_casos_penalizados.json",
        "ia_aprobados": EVAL_DIR / "marco21_ia_perfil_aprobados.json",
        "ia_penalizados": EVAL_DIR / "marco21_ia_perfil_penalizados.json",
        "ia_comparacion": EVAL_DIR / "marco21_ia_comparacion.json",
        "ia_desacuerdos": EVAL_DIR / "marco21_ia_desacuerdos.json",
        "auditoria_ia": EVAL_DIR / "marco21_ia_auditoria_precondicion.md",
    }
    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": "2.0.0",
        "conteos": registry["conteos"],
        "casos_disponibles": list_experimental_cases(),
        "artefactos": {key: path.is_file() for key, path in files.items()},
        "nota": (
            "Investigación IA 2.1.1-exp (OpenAI/Claude). "
            "Artefactos opencv_proxy están archivados y no cuentan como multimodal. "
            "No publica probabilidad de aprobación TikTok."
        ),
    }


@app.get("/api/experimental/informe/{case_id}")
def experimental_informe(case_id: str) -> dict:
    from app.marco21_report import build_experimental_report

    if Path(case_id).name != case_id:
        raise HTTPException(400, "Identificador no válido.")
    try:
        return build_experimental_report(case_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/experimental/frames/{case_id}/{name}")
def experimental_frame(case_id: str, name: str):
    from app.marco21_analysis import experimental_root

    if Path(case_id).name != case_id or Path(name).name != name:
        raise HTTPException(400, "Ruta no válida.")
    path = experimental_root() / "frames" / case_id / name
    if not path.is_file():
        raise HTTPException(404, "No está ese fotograma.")
    return FileResponse(path)


@app.get("/api/experimental/comparacion")
def experimental_comparacion() -> dict:
    for name in ("marco21_ia_comparacion.json", "marco21_comparacion.json"):
        path = EVAL_DIR / name
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise HTTPException(404, "Todavía no está la comparación Marco 2.1 IA.")


@app.get("/api/experimental/indice")
def experimental_indice() -> dict:
    path = EVAL_DIR / "marco21_ia_desacuerdos.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    legacy = EVAL_DIR / "marco21_indice.json"
    if legacy.is_file():
        return json.loads(legacy.read_text(encoding="utf-8"))
    raise HTTPException(404, "Todavía no está el dual OpenAI/Claude ni el índice legado.")


def _mount_frontend() -> None:
    dist = get_settings().frontend_dist
    index = dist / "index.html"
    if not index.is_file():
        return
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        root = dist.resolve()
        candidate = (dist / full_path).resolve()
        if candidate.is_file() and (candidate == root or root in candidate.parents):
            return FileResponse(candidate)
        return FileResponse(index)


_mount_frontend()
