"""Proveedor Claude de secuencias (mismo contrato que OpenAI)."""

from __future__ import annotations

import base64
import json
import logging
import time
from pathlib import Path

import httpx

from app.config import get_settings
from app.providers.sequence_contract import (
    BLIND_RESEARCH_PROMPT,
    estimate_usd_claude,
    parse_json_object,
)

log = logging.getLogger("marco21.ia.claude")


def claude_provider_status(allow_external: bool, experimental_flag: bool = False) -> dict:
    settings = get_settings()
    if not settings.anthropic_api_key:
        return {
            "available": False,
            "provider": "claude",
            "detail": "Falta ANTHROPIC_API_KEY. Fase 4 aborta sin fallback OpenCV.",
        }
    if not allow_external and not experimental_flag:
        return {
            "available": False,
            "provider": "claude",
            "detail": "allow_external_ai apagado y sin flag experimental.",
        }
    return {
        "available": True,
        "provider": "claude",
        "detail": f"Secuencias con {settings.claude_vision_model}. Ciego a etiquetas.",
        "model": settings.claude_vision_model,
    }


class ClaudeSequenceProvider:
    name = "claude"

    def __init__(self, allow_external: bool = False, experimental_flag: bool = False):
        self.allow_external = allow_external
        self.experimental_flag = experimental_flag
        self.settings = get_settings()

    def analyze_sequences(self, sequences: list[dict], usage_path: Path | None = None) -> dict:
        status = claude_provider_status(self.allow_external, self.experimental_flag)
        if not status["available"]:
            return {
                "status": "unavailable",
                "provider": "claude",
                "detail": status["detail"],
                "resultado": None,
                "usage": None,
            }
        content: list[dict] = [{"type": "text", "text": BLIND_RESEARCH_PROMPT}]
        content.append(
            {
                "type": "text",
                "text": (
                    "Secuencias temporales. No se te da carpeta ni resultado de moderación. "
                    "Analiza solo lo visible en los fotogramas."
                ),
            }
        )
        frames_sent = 0
        for window in sequences[:12]:
            content.append(
                {
                    "type": "text",
                    "text": (
                        f"Ventana {window.get('timestamp_inicio')}–{window.get('timestamp_fin')} s "
                        f"(motivo: {window.get('motivo')})."
                    ),
                }
            )
            for frame in (window.get("frames") or [])[:6]:
                path = Path(frame["path"])
                if not path.is_file():
                    continue
                media_type = "image/jpeg"
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")
                content.append({"type": "text", "text": f"t={frame['t']:.3f}s"})
                content.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": encoded,
                        },
                    }
                )
                frames_sent += 1
        if frames_sent == 0:
            return {
                "status": "error",
                "provider": "claude",
                "detail": "No había JPEG para enviar.",
                "resultado": None,
                "usage": None,
            }
        log.info(
            "Claude request model=%s frames=%s ventanas=%s…",
            self.settings.claude_vision_model,
            frames_sent,
            min(12, len(sequences)),
        )
        t0 = time.monotonic()
        response = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": self.settings.claude_vision_model,
                # 1600 truncaba el JSON a mitad de hallazgos (causa raíz de parse_error).
                "max_tokens": 4096,
                "temperature": 0.2,
                "messages": [{"role": "user", "content": content}],
            },
            timeout=180,
        )
        log.info("Claude HTTP %s en %.1fs", response.status_code, time.monotonic() - t0)
        if response.status_code >= 400:
            if response.status_code == 404:
                detail = "Claude no está disponible: el modelo configurado ya no responde. El puntaje no cambia."
            else:
                detail = f"Claude no respondió (HTTP {response.status_code}). El puntaje no cambia."
            return {
                "status": "error",
                "provider": "claude",
                "detail": detail,
                "resultado": None,
                "usage": None,
            }
        payload = response.json()
        parts = payload.get("content") or []
        message = "".join(part.get("text", "") for part in parts if part.get("type") == "text")
        usage_raw = payload.get("usage") or {}
        input_tokens = int(usage_raw.get("input_tokens") or 0)
        output_tokens = int(usage_raw.get("output_tokens") or 0)
        usage = {
            "provider": "claude",
            "model": self.settings.claude_vision_model,
            "frames_sent": frames_sent,
            "prompt_tokens": input_tokens,
            "completion_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "usd_estimado": estimate_usd_claude(
                input_tokens, output_tokens, self.settings.claude_vision_model
            ),
        }
        if usage_path is not None:
            usage_path.parent.mkdir(parents=True, exist_ok=True)
            usage_path.write_text(json.dumps(usage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {
            "status": "ok",
            "provider": "claude",
            "detail": status["detail"],
            "resultado": parse_json_object(message),
            "usage": usage,
            "raw_text": message,
        }
