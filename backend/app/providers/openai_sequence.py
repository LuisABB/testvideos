"""Proveedor OpenAI de secuencias (Marco 2.1 investigación IA)."""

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
    estimate_usd_openai,
    extract_openai_message_text,
    parse_json_object,
)

log = logging.getLogger("marco21.ia.openai")


def sequence_provider_status(allow_external: bool, experimental_flag: bool = False) -> dict:
    settings = get_settings()
    if settings.ai_provider in {"", "none"}:
        return {
            "available": False,
            "provider": "none",
            "detail": "AI_PROVIDER=none. Investigación IA aborta (sin fallback OpenCV).",
        }
    if settings.ai_provider not in {"openai", "both"}:
        return {
            "available": False,
            "provider": settings.ai_provider,
            "detail": "OpenAI no está seleccionado (AI_PROVIDER debe ser openai o both).",
        }
    if not settings.openai_api_key:
        return {"available": False, "provider": "openai", "detail": "Falta OPENAI_API_KEY."}
    if not allow_external and not experimental_flag:
        return {
            "available": False,
            "provider": "openai",
            "detail": "allow_external_ai apagado y sin flag experimental.",
        }
    return {
        "available": True,
        "provider": "openai",
        "detail": f"Secuencias con {settings.openai_vision_model}. Ciego a etiquetas.",
        "model": settings.openai_vision_model,
    }


class OpenAISequenceProvider:
    name = "openai"

    def __init__(self, allow_external: bool = False, experimental_flag: bool = False):
        self.allow_external = allow_external
        self.experimental_flag = experimental_flag
        self.settings = get_settings()

    def analyze_sequences(self, sequences: list[dict], usage_path: Path | None = None) -> dict:
        status = sequence_provider_status(self.allow_external, self.experimental_flag)
        if not status["available"]:
            return {
                "status": "unavailable",
                "provider": status["provider"],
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
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")
                content.append({"type": "text", "text": f"t={frame['t']:.3f}s"})
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                    }
                )
                frames_sent += 1
        if frames_sent == 0:
            return {
                "status": "error",
                "provider": "openai",
                "detail": "No había JPEG para enviar.",
                "resultado": None,
                "usage": None,
            }
        log.info(
            "OpenAI request model=%s frames=%s ventanas=%s…",
            self.settings.openai_vision_model,
            frames_sent,
            min(12, len(sequences)),
        )
        t0 = time.monotonic()
        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
            json={
                "model": self.settings.openai_vision_model,
                "messages": [{"role": "user", "content": content}],
                # Modelos nuevos (p. ej. gpt-6.x): max_completion_tokens;
                # temperature solo default (1) — no enviar el campo.
                # 1600 truncaba el JSON a mitad de hallazgos (causa raíz de parse_error).
                "max_completion_tokens": 4096,
            },
            timeout=180,
        )
        log.info("OpenAI HTTP %s en %.1fs", response.status_code, time.monotonic() - t0)
        if response.status_code >= 400:
            return {
                "status": "error",
                "provider": "openai",
                "detail": f"HTTP {response.status_code}: {response.text[:300]}",
                "resultado": None,
                "usage": None,
            }
        payload = response.json()
        message_obj = (payload.get("choices") or [{}])[0].get("message") or {}
        message = extract_openai_message_text(message_obj)
        if not message.strip():
            # Algunos modelos (gpt-6.x) dejan content vacío pese a completion_tokens>0.
            log.warning(
                "OpenAI content vacío (keys message=%s). completion_tokens pueden ir a reasoning.",
                list(message_obj.keys()),
            )
        usage_raw = payload.get("usage") or {}
        prompt_tokens = int(usage_raw.get("prompt_tokens") or usage_raw.get("input_tokens") or 0)
        completion_tokens = int(
            usage_raw.get("completion_tokens") or usage_raw.get("output_tokens") or 0
        )
        usage = {
            "provider": "openai",
            "model": self.settings.openai_vision_model,
            "frames_sent": frames_sent,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": int(usage_raw.get("total_tokens") or prompt_tokens + completion_tokens),
            "usd_estimado": estimate_usd_openai(
                prompt_tokens, completion_tokens, self.settings.openai_vision_model
            ),
            "message_keys": list(message_obj.keys()),
        }
        if usage_path is not None:
            usage_path.parent.mkdir(parents=True, exist_ok=True)
            usage_path.write_text(json.dumps(usage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        parsed = parse_json_object(message)
        return {
            "status": "ok",
            "provider": "openai",
            "detail": status["detail"],
            "resultado": parsed,
            "usage": usage,
            "raw_text": message,
            "raw_message": message_obj,
        }


# Compatibilidad con imports antiguos
BLIND_PROMPT = BLIND_RESEARCH_PROMPT
