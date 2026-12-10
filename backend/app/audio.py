"""Silencio y transcripción opcional.

No hay un identificador de música en esta instalación: no se inventan pistas.
Una pista ausente no se trata como infracción automática.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from app.config import get_settings

_START = re.compile(r"silence_start:\s*(-?\d+(?:\.\d+)?)")
_END = re.compile(r"silence_end:\s*(-?\d+(?:\.\d+)?)\s*\|\s*silence_duration:\s*(-?\d+(?:\.\d+)?)")
_VOLUME = re.compile(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")


def music_status() -> dict:
    return {
        "available": False,
        "detail": (
            "No hay un identificador de música configurado. "
            "Hace falta una base de huellas de audio con licencia. No se informa ninguna pista."
        ),
    }


def transcription_status(allow_external: bool) -> dict:
    settings = get_settings()
    provider = settings.whisper_provider
    if provider in {"", "none"}:
        return {
            "available": False,
            "provider": "none",
            "detail": "No hay motor de transcripción. Define WHISPER_PROVIDER=faster_whisper (local) u openai.",
        }
    if provider == "faster_whisper":
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return {
                "available": False,
                "provider": provider,
                "detail": "WHISPER_PROVIDER=faster_whisper, pero el paquete no está instalado. El silencio sí se mide.",
            }
        return {
            "available": True,
            "provider": provider,
            "detail": f"faster-whisper, modelo {settings.whisper_model}, en este equipo. La primera vez descarga el modelo.",
        }
    if provider == "openai":
        if not settings.openai_api_key:
            return {
                "available": False,
                "provider": provider,
                "detail": "Falta OPENAI_API_KEY en el entorno del servidor.",
            }
        if not allow_external:
            return {
                "available": False,
                "provider": provider,
                "detail": "La transcripción externa está apagada. El audio no sale de este equipo.",
            }
        return {
            "available": True,
            "provider": provider,
            "detail": (
                f"Se enviará el audio a OpenAI ({settings.openai_transcribe_model}). "
                "OpenAI cobra por minuto; consulta el precio vigente antes de activarlo."
            ),
        }
    return {"available": False, "provider": provider, "detail": f"Proveedor desconocido: {provider}."}


def detect_silence(path: Path, duration: float) -> dict:
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(path),
            "-af",
            "silencedetect=noise=-35dB:d=0.45,volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    log = (result.stderr or "") + "\n" + (result.stdout or "")
    starts = [float(value) for value in _START.findall(log)]
    ends = [(float(end), float(dur)) for end, dur in _END.findall(log)]
    segments = []
    for index, start in enumerate(starts):
        if index < len(ends):
            end, span = ends[index]
            segments.append({"start_s": round(max(0.0, start), 3), "end_s": round(end, 3), "duration_s": round(span, 3)})
        else:
            end = duration
            segments.append(
                {
                    "start_s": round(max(0.0, start), 3),
                    "end_s": round(end, 3),
                    "duration_s": round(max(0.0, end - start), 3),
                }
            )
    volume = _VOLUME.search(log)
    mean_db = float(volume.group(1)) if volume else None
    silent_s = sum(item["duration_s"] for item in segments)
    return {
        "segments": segments,
        "silent_s": round(silent_s, 3),
        "mean_volume_db": mean_db,
        "formula": "silencedetect de FFmpeg con noise=-35 dB y duración mínima 0.45 s. El volumen medio sale de volumedetect.",
    }


def transcribe(path: Path, allow_external: bool) -> dict:
    status = transcription_status(allow_external)
    if not status["available"]:
        return {"status": "unavailable", "detail": status["detail"], "text": "", "segments": []}
    settings = get_settings()
    if settings.whisper_provider == "faster_whisper":
        from faster_whisper import WhisperModel

        model = WhisperModel(settings.whisper_model, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(str(path), language="es")
        pieces = []
        texts = []
        for segment in segments:
            pieces.append({"start_s": round(segment.start, 3), "end_s": round(segment.end, 3), "text": segment.text.strip()})
            texts.append(segment.text.strip())
        return {"status": "ok", "detail": status["detail"], "text": " ".join(texts).strip(), "segments": pieces}
    return _openai_transcribe(path, settings, status["detail"])


def _openai_transcribe(path: Path, settings, detail: str) -> dict:
    import httpx

    with path.open("rb") as handle:
        response = httpx.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            files={"file": (path.name, handle, "application/octet-stream")},
            data={"model": settings.openai_transcribe_model, "language": "es", "response_format": "verbose_json"},
            timeout=180,
        )
    if response.status_code >= 400:
        return {"status": "error", "detail": f"OpenAI respondió {response.status_code}.", "text": "", "segments": []}
    payload = response.json()
    segments = [
        {"start_s": round(item.get("start", 0), 3), "end_s": round(item.get("end", 0), 3), "text": item.get("text", "").strip()}
        for item in payload.get("segments", [])
    ]
    return {"status": "ok", "detail": detail, "text": payload.get("text", "").strip(), "segments": segments}


def analyze_audio(path: Path, meta: dict, allow_external: bool) -> dict:
    if not meta.get("has_audio"):
        return {
            "has_audio": False,
            "silence": None,
            "transcript": {"status": "skipped", "detail": "No hay pista que transcribir.", "text": "", "segments": []},
            "music": music_status(),
            "findings": [
                {
                    "id": "no-audio-1",
                    "module": "audio",
                    "type": "no_audio",
                    "severity": "info",
                    "start_s": 0,
                    "end_s": meta.get("duration_s") or 0,
                    "title": "El archivo no trae pista de audio",
                    "reason": (
                        "ffprobe no encontró una pista de audio. Eso no es lo mismo que un plano sin movimiento, "
                        "y no se toma como infracción automática. La Content Policy de México, en la consulta del "
                        "22 de octubre de 2026, sí menciona la falta de interacción verbal como contenido de baja "
                        "calidad: hay que revisarlo a mano."
                    ),
                    "recommendation": "Si el video debe demostrar el reloj en voz alta, graba una narración. Si va a ir mudo a propósito, comprueba la política vigente antes de publicar.",
                    "confidence": 0.99,
                    "confidence_basis": "La confianza es alta porque ffprobe no vio ninguna pista, no porque se juzgue la política.",
                    "metric_name": "audio_streams",
                    "metric_value": 0,
                    "metric_formula": "Número de pistas de audio que reporta ffprobe.",
                    "metrics": {},
                    "evidence": [],
                }
            ],
        }
    silence = detect_silence(path, float(meta.get("duration_s") or 0))
    transcript = transcribe(path, allow_external)
    findings = []
    duration = float(meta.get("duration_s") or 0) or 1
    if silence["silent_s"] >= duration * 0.85:
        findings.append(
            {
                "id": "silence-1",
                "module": "audio",
                "type": "silence",
                "severity": "info",
                "start_s": 0,
                "end_s": round(duration, 3),
                "title": "La pista está en silencio casi todo el tiempo",
                "reason": (
                    f"Los tramos bajo −35 dB suman {silence['silent_s']:.2f} s de {duration:.2f} s. "
                    "Hay audio, pero no hay voz ni música audible con este umbral. No es una infracción automática."
                ),
                "recommendation": "Escucha el archivo. Si esperabas narración, vuelve a exportar el audio.",
                "confidence": 0.8,
                "confidence_basis": "Confianza fija de 0.80 para un silencio que cubre al menos el 85 % de la duración, medido con silencedetect.",
                "metric_name": "silent_ratio",
                "metric_value": round(silence["silent_s"] / duration, 4),
                "metric_formula": silence["formula"],
                "metrics": {"mean_volume_db": silence["mean_volume_db"] or 0},
                "evidence": [],
            }
        )
    return {
        "has_audio": True,
        "silence": silence,
        "transcript": transcript,
        "music": music_status(),
        "findings": findings,
    }
