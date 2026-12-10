"""Linea base: corre videos por el mismo camino que POST /api/videos + /analyze.
Usa la API real (TestClient), DATA_DIR temporal, AI_PROVIDER=none. No toca la logica de puntaje.
Uso: baseline_run.py <carpeta_videos> <salida_dir> <etiqueta>
"""
import json, os, sys, time, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
folder, out, label = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
os.environ["AI_PROVIDER"] = "none"
os.environ["WHISPER_PROVIDER"] = "none"
os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="marco_baseline_")
from fastapi.testclient import TestClient
from app.main import app

out.mkdir(parents=True, exist_ok=True)
results = []
with TestClient(app) as c:
    thresholds = c.get("/api/settings").json()
    for path in sorted(folder.glob("*.mp4")):
        t0 = time.time()
        with path.open("rb") as fh:
            r = c.post("/api/videos", files={"file": (path.name, fh, "video/mp4")})
        r.raise_for_status()
        vid = r.json()["id"]
        aid = c.post(f"/api/videos/{vid}/analyze").json()["analysis_id"]
        while True:
            a = c.get(f"/api/analyses/{aid}").json()
            if a["status"] in ("done", "error"):
                break
            time.sleep(1)
        rep = a.get("report")
        print(path.name, a["status"], a.get("error"), rep and rep["global_risk_score"], f"{time.time()-t0:.0f}s", flush=True)
        results.append({"id": path.stem, "label": label, "status": a["status"], "error": a.get("error"), "report": rep})
(out / "raw_reports.json").write_text(json.dumps({"settings": thresholds, "results": results}, ensure_ascii=False, indent=1))
