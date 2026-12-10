# Auditoría: OpenAI multimodal no se ejecutó (corrida previa)

Fecha de verificación: 2026-11-12.

## Hallazgo

La corrida Marco 2.1 previa **no usó visión multimodal**. Todos los análisis fueron `opencv_proxy`.

Evidencia:

- `modo_analisis: opencv_proxy` en los 18 JSON de `data/experimental/analyses/` (ahora archivados).
- `proveedor_status.provider = none` / `AI_PROVIDER=none`.
- `usage: null`; no existía `data/experimental/usage/`.
- Script `run_marco21.py` con `force_proxy=True` por defecto.
- `.env`: `AI_PROVIDER=none`, `OPENAI_API_KEY` vacío.

## Archivo

Los artefactos OpenCV se movieron a:

- `evaluacion/archivo_opencv_proxy/`
- `data/experimental/archivo_opencv_proxy/`

**No son evidencia de investigación visual con IA.** No se mezclan con `evaluacion/marco21_ia_*`.

## Precondición para la investigación IA

1. `AI_PROVIDER=openai` y `OPENAI_API_KEY` no vacío.
2. Flag experimental / `allow_external_ai` o `--multimodal`.
3. Fase 4: `ANTHROPIC_API_KEY` + `CLAUDE_VISION_MODEL`.
4. Sin fallback silencioso a OpenCV: si falta clave, el runner aborta.
