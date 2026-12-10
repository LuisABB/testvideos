import time
from pathlib import Path

from tests.test_motion import _write_mp4, blank, draw_watch


def _static(path: Path) -> None:
    frame = draw_watch(blank(w=360, h=640, color=(24, 28, 36)), (50, 160, 200))
    _write_mp4(path, [frame] * (25 * 4), fps=25)


def test_corrupt_upload_has_no_report(client, tmp_path: Path):
    bad = tmp_path / "roto.mp4"
    bad.write_bytes(b"esto no es un video" + bytes(range(200)))
    response = client.post("/api/videos", files={"file": ("roto.mp4", bad.read_bytes(), "video/mp4")})
    assert response.status_code == 422
    assert response.json()["detail"]
    assert client.get("/api/videos").json()["videos"] == []


def test_static_video_report_and_delete(client, tmp_path: Path):
    path = tmp_path / "foto.mp4"
    _static(path)
    response = client.post("/api/videos", files={"file": ("foto.mp4", path.read_bytes(), "video/mp4")})
    assert response.status_code == 200, response.text
    video = response.json()
    assert video["has_audio"] is False
    assert video["width"] == 360
    assert video["height"] == 640
    assert video["fps"]
    assert video["aspect"]
    assert video["thumbnails"]
    original = client.get(video["file_url"]).content

    started = client.post(f"/api/videos/{video['id']}/analyze")
    assert started.status_code == 200
    analysis_id = started.json()["analysis_id"]
    report = None
    for _ in range(120):
        current = client.get(f"/api/analyses/{analysis_id}").json()
        if current["status"] in {"done", "error"}:
            report = current
            break
        time.sleep(0.5)
    assert report is not None
    assert report["status"] == "done", report.get("error")
    body = report["report"]
    assert body["category"] == "riesgo_alto"
    assert body["global_formula"]
    assert body["detector_confidence"] is not None
    assert "aprobado" not in body["disclaimer"].lower()
    assert any(item["severity"] == "alto" for item in body["findings"])
    evidence = [item for finding in body["findings"] for item in finding["evidence"]]
    assert evidence
    image = client.get(evidence[0]["url"])
    assert image.status_code == 200
    assert image.content[:2] == b"\xff\xd8"
    assert client.get(video["file_url"]).content == original

    history = client.get("/api/history").json()
    assert history["items"]
    assert history["frequent_risks"]

    assert client.delete(f"/api/videos/{video['id']}").status_code == 200
    assert client.get(f"/api/videos/{video['id']}").status_code == 404


def test_settings_do_not_expose_secrets(client):
    payload = client.get("/api/settings").json()
    assert "OPENAI_API_KEY" not in str(payload)
    assert payload["engines"]["ocr"]["available"] is True
    assert payload["engines"]["vision"]["available"] is False
    assert payload["engines"]["music"]["available"] is False
    updated = client.put("/api/settings", json={"min_finding_s": 1.0, "allow_external_ai": False})
    assert updated.status_code == 200
    assert updated.json()["thresholds"]["min_finding_s"] == 1.0
    rejected = client.put("/api/settings", json={"min_finding_s": 50})
    assert rejected.status_code == 422
