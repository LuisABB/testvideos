"""Llamada a chat completions que se adapta si el modelo rechaza un parámetro."""

from __future__ import annotations

import httpx

CHAT_URL = "https://api.openai.com/v1/chat/completions"


def _error_text(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return (response.text or "").lower()
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict):
        parts = [str(error.get("message") or ""), str(error.get("param") or ""), str(error.get("code") or "")]
        return " ".join(parts).lower()
    return (response.text or "").lower()


def _without_rejected_params(body: dict, error_text: str) -> dict | None:
    """Quita temperature o cambia max_tokens por max_completion_tokens, o al revés."""
    updated = dict(body)
    changed = False
    if "temperature" in updated and "temperature" in error_text:
        updated.pop("temperature", None)
        changed = True
    rejected_completion = "max_completion_tokens" in error_text
    rejected_max_tokens = "max_tokens" in error_text
    if rejected_max_tokens and "max_tokens" in updated:
        tokens = updated.pop("max_tokens")
        updated.setdefault("max_completion_tokens", tokens)
        changed = True
    elif rejected_completion and "max_completion_tokens" in updated:
        tokens = updated.pop("max_completion_tokens")
        updated.setdefault("max_tokens", tokens)
        changed = True
    return updated if changed else None


def post_chat_completions(api_key: str, body: dict, timeout: float = 180) -> httpx.Response:
    """POST a OpenAI. Si rechaza temperature o max_tokens, reintenta sin ese parámetro."""
    headers = {"Authorization": f"Bearer {api_key}"}
    current = dict(body)
    response = httpx.post(CHAT_URL, headers=headers, json=current, timeout=timeout)
    for _ in range(3):
        if response.status_code < 400:
            return response
        nxt = _without_rejected_params(current, _error_text(response))
        if nxt is None:
            # Último recurso: si el cuerpo aún lleva temperature o max_tokens, quítalos.
            fallback = dict(current)
            dropped = False
            if "temperature" in fallback:
                fallback.pop("temperature", None)
                dropped = True
            if "max_tokens" in fallback and "max_completion_tokens" not in fallback:
                fallback["max_completion_tokens"] = fallback.pop("max_tokens")
                dropped = True
            if not dropped or fallback == current:
                return response
            nxt = fallback
        current = nxt
        response = httpx.post(CHAT_URL, headers=headers, json=current, timeout=timeout)
    return response
