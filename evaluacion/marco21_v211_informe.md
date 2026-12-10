# Marco 2.1.1-exp — informe de esquema segmentado

Detector producción: 2.0.0. Experimental: 2.1.1-exp.

2.1.1-exp. Originales en data/experimental/ia/analyses/ intactos. Derivados en analyses_v211/. Sin umbrales de sanción. Sin predicción TikTok.

## Causa raíz corregida

1. El booleano global `slideshow` ya no es la categoría única: cada segmento tiene `tipo_visual`.
2. Fase 2 cuenta por campos estructurados (`tipo_visual`, niveles de movimiento), no por texto libre en `caracteristica`.
3. Contradicciones narrativa↔JSON se registran como `inconsistencia_modelo` sin corrección silenciosa.
4. Una fotografía aislada se reporta como fenómeno + duración + proporción; no como infracción.

## Antes / después (filtro problemáticos)

| Caso | Grupo | Provider | Antes (vocabulario) | Después (estructurados) | Still-like | Inconsistencias |
|---|---|---|---:|---:|---:|---:|
| `28cde7bc28dd029accf010fffcb11a52` | aprobado_afirmado | openai | 0 | 9 | 5 | 3 |
| `28cde7bc28dd029accf010fffcb11a52` | aprobado_afirmado | claude | 6 | 12 | 5 | 0 |
| `2a31cf095a32951b0e232c156b2ad92d` | aprobado_afirmado | openai | 0 | 10 | 6 | 4 |
| `2a31cf095a32951b0e232c156b2ad92d` | aprobado_afirmado | claude | 7 | 10 | 3 | 0 |
| `3a9500ad9987404649a033d9ac05f386` | aprobado_afirmado | openai | 0 | 8 | 2 | 2 |
| `3a9500ad9987404649a033d9ac05f386` | aprobado_afirmado | claude | 9 | 9 | 0 | 4 |
| `4f0e309c655ffa9ba4a9cdf82cb7572f` | aprobado_afirmado | openai | 0 | 7 | 4 | 0 |
| `4f0e309c655ffa9ba4a9cdf82cb7572f` | aprobado_afirmado | claude | 6 | 9 | 3 | 0 |
| `53753fd2a49429666ca9aa2e2ec68243` | aprobado_afirmado | openai | 0 | 9 | 6 | 0 |
| `53753fd2a49429666ca9aa2e2ec68243` | aprobado_afirmado | claude | 9 | 13 | 2 | 5 |
| `5c44baf3eb4e2b892d7ff78283529035` | aprobado_afirmado | openai | 0 | 9 | 7 | 0 |
| `5c44baf3eb4e2b892d7ff78283529035` | aprobado_afirmado | claude | 9 | 9 | 9 | 0 |
| `72fbd508152e6ecfa73a1754ae93a460` | aprobado_afirmado | openai | 0 | 9 | 7 | 2 |
| `72fbd508152e6ecfa73a1754ae93a460` | aprobado_afirmado | claude | 4 | 11 | 11 | 0 |
| `7684497442854718740` | penalizado_afirmado | openai | 0 | 9 | 6 | 4 |
| `7684497442854718740` | penalizado_afirmado | claude | 6 | 12 | 1 | 3 |
| `7687468644309208341` | penalizado_afirmado | openai | 0 | 8 | 5 | 0 |
| `7687468644309208341` | penalizado_afirmado | claude | 10 | 10 | 0 | 1 |
| `7688988842359049492` | penalizado_afirmado | openai | 0 | 10 | 6 | 2 |
| `7688988842359049492` | penalizado_afirmado | claude | 11 | 14 | 2 | 0 |
| `7694527491192540436` | penalizado_afirmado | openai | 0 | 7 | 5 | 2 |
| `7694527491192540436` | penalizado_afirmado | claude | 10 | 11 | 0 | 3 |
| `7696010953292303637` | penalizado_afirmado | openai | 0 | 7 | 3 | 4 |
| `7696010953292303637` | penalizado_afirmado | claude | 0 | 9 | 4 | 4 |
| `87133ec32c29bc3f47d4faa250f8fa65` | aprobado_afirmado | openai | 0 | 7 | 3 | 2 |
| `87133ec32c29bc3f47d4faa250f8fa65` | aprobado_afirmado | claude | 1 | 11 | 6 | 0 |
| `87a92295413dc441eff85a33f4ef617f` | aprobado_afirmado | openai | 0 | 8 | 5 | 0 |
| `87a92295413dc441eff85a33f4ef617f` | aprobado_afirmado | claude | 8 | 12 | 3 | 1 |
| `bd5189595efff51ba386dc80bbdfa77f` | aprobado_afirmado | openai | 0 | 8 | 5 | 0 |
| `bd5189595efff51ba386dc80bbdfa77f` | aprobado_afirmado | claude | 7 | 8 | 8 | 1 |
| `d4eef6fa831aa2136f10b5dd8275c15d` | aprobado_afirmado | openai | 0 | 8 | 7 | 0 |
| `d4eef6fa831aa2136f10b5dd8275c15d` | aprobado_afirmado | claude | 7 | 12 | 4 | 1 |
| `e606325d753bff555d876f8610959e38` | aprobado_afirmado | openai | 0 | 10 | 5 | 1 |
| `e606325d753bff555d876f8610959e38` | aprobado_afirmado | claude | 4 | 12 | 5 | 0 |
| `e9a918652cbee53787952a2d76b94988` | aprobado_afirmado | openai | 0 | 9 | 5 | 2 |
| `e9a918652cbee53787952a2d76b94988` | aprobado_afirmado | claude | 5 | 12 | 12 | 0 |

## Conteos agregados por fenómeno

### openai

**Penalizados afirmados** (n_videos=5)

| Fenómeno | segmentos | videos_con | duración_unión_s |
|---|---:|---:|---:|
| fotografia_fija | 13 | 5 | 20.574 |
| diapositivas | 0 | 0 | 0.0 |
| congelamientos | 1 | 1 | 0.94 |
| plano_real_poco_movimiento | 11 | 4 | 15.45 |
| movimiento_fisico_producto | 13 | 4 | 18.265 |
| movimiento_humano | 33 | 4 | 54.953 |

**Aprobados afirmados** (n_videos=13)

| Fenómeno | segmentos | videos_con | duración_unión_s |
|---|---:|---:|---:|
| fotografia_fija | 21 | 12 | 35.064 |
| diapositivas | 0 | 0 | 0.0 |
| congelamientos | 3 | 3 | 6.104 |
| plano_real_poco_movimiento | 43 | 12 | 60.198 |
| movimiento_fisico_producto | 55 | 13 | 78.102 |
| movimiento_humano | 103 | 12 | 156.924 |

### claude

**Penalizados afirmados** (n_videos=5)

| Fenómeno | segmentos | videos_con | duración_unión_s |
|---|---:|---:|---:|
| fotografia_fija | 2 | 1 | 2.857 |
| diapositivas | 4 | 3 | 6.186 |
| congelamientos | 0 | 0 | 0.0 |
| plano_real_poco_movimiento | 1 | 1 | 0.408 |
| movimiento_fisico_producto | 10 | 4 | 16.643 |
| movimiento_humano | 21 | 2 | 27.505 |

**Aprobados afirmados** (n_videos=13)

| Fenómeno | segmentos | videos_con | duración_unión_s |
|---|---:|---:|---:|
| fotografia_fija | 0 | 0 | 0.0 |
| diapositivas | 68 | 12 | 84.735 |
| congelamientos | 3 | 3 | 4.547 |
| plano_real_poco_movimiento | 0 | 0 | 0.0 |
| movimiento_fisico_producto | 30 | 6 | 38.235 |
| movimiento_humano | 104 | 10 | 127.566 |

## Registro de contradicciones

Total: 51

| Caso | Provider | Código | Detalle | Timestamps |
|---|---|---|---|---|
| `28cde7bc28dd029accf010fffcb11a52` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 0.0–1.357 |
| `28cde7bc28dd029accf010fffcb11a52` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 4.0–6.0 |
| `28cde7bc28dd029accf010fffcb11a52` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 13.982–14.5 |
| `2a31cf095a32951b0e232c156b2ad92d` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 0.0–1.0 |
| `2a31cf095a32951b0e232c156b2ad92d` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 3.756–4.5 |
| `2a31cf095a32951b0e232c156b2ad92d` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 6.156–7.512 |
| `2a31cf095a32951b0e232c156b2ad92d` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 12.834–14.199 |
| `3a9500ad9987404649a033d9ac05f386` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 2.087–3.756 |
| `3a9500ad9987404649a033d9ac05f386` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 11.582–13.138 |
| `3a9500ad9987404649a033d9ac05f386` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 0.0–2.087 |
| `3a9500ad9987404649a033d9ac05f386` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 3.861–5.322 |
| `3a9500ad9987404649a033d9ac05f386` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 8.66–10.5 |
| `3a9500ad9987404649a033d9ac05f386` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 10.5–11.582 |
| `53753fd2a49429666ca9aa2e2ec68243` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 2.922–3.756 |
| `53753fd2a49429666ca9aa2e2ec68243` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 7.0–8.034 |
| `53753fd2a49429666ca9aa2e2ec68243` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 7.0–8.034 |
| `53753fd2a49429666ca9aa2e2ec68243` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 9.5–12.0 |
| `53753fd2a49429666ca9aa2e2ec68243` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 9.5–12.0 |
| `72fbd508152e6ecfa73a1754ae93a460` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 8.5–11.0 |
| `72fbd508152e6ecfa73a1754ae93a460` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 13.982–15.017 |
| `7684497442854718740` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 0.0–1.147 |
| `7684497442854718740` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 2.5–3.5 |
| `7684497442854718740` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 5.947–7.0 |
| `7684497442854718740` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 7.5–9.182 |
| `7684497442854718740` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 0.0–1.147 |
| `7684497442854718740` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 2.5–3.548 |
| `7684497442854718740` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 5.947–7.5 |
| `7687468644309208341` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 3.5–5.5 |
| `7688988842359049492` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 2.5–3.5 |
| `7688988842359049492` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 7.304–9.182 |
| `7694527491192540436` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 3.9–5.1 |
| `7694527491192540436` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 5.2–10.0 |
| `7694527491192540436` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 3.9–5.1 |
| `7694527491192540436` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 10.1–11.0 |
| `7694527491192540436` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 11.0–11.9 |
| `7696010953292303637` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 0.0–1.357 |
| `7696010953292303637` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 7.0–8.5 |
| `7696010953292303637` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 8.5–10.5 |
| `7696010953292303637` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 10.5–15.017 |
| `7696010953292303637` | claude | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 0.0–1.357 |
| `7696010953292303637` | claude | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 9.0–10.5 |
| `7696010953292303637` | claude | `foto_con_movimiento_producto` | tipo_visual=foto_estatica con movimiento_producto medio/alto sin evidencia narrativa. | 9.0–10.5 |
| `7696010953292303637` | claude | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 10.5–15.017 |
| `87133ec32c29bc3f47d4faa250f8fa65` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 0.0–1.0 |
| `87133ec32c29bc3f47d4faa250f8fa65` | openai | `foto_con_movimiento_producto` | tipo_visual=foto_estatica con movimiento_producto medio/alto sin evidencia narrativa. | 0.0–1.0 |
| `87a92295413dc441eff85a33f4ef617f` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 4.0–5.2 |
| `bd5189595efff51ba386dc80bbdfa77f` | claude | `narrativa_movimiento_vs_bool_producto_false` | Narrativa de movimiento real del producto con movimiento_producto=ninguno o producto_se_mueve=false. | 3.339–5.634 |
| `d4eef6fa831aa2136f10b5dd8275c15d` | claude | `narrativa_freeze_vs_tipo` | Narrativa de congelamiento con tipo_visual=zoom_sobre_foto. | 7.721–8.451 |
| `e606325d753bff555d876f8610959e38` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 12.0–14.399 |
| `e9a918652cbee53787952a2d76b94988` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 6.469–8.5 |
| `e9a918652cbee53787952a2d76b94988` | openai | `narrativa_foto_vs_bool_slideshow_false` | Narrativa de fotografía fija con slideshow/usa_fotografias=false. | 11.895–13.5 |

## Resultados individuales (18 videos)

### `28cde7bc28dd029accf010fffcb11a52` — 28cde7bc28dd029accf010fffcb11a52.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=9, antes_filtro=0, segmentos=9, inconsistencias=3
  - fotografia_fija: n=2, dur=3.357s, prop=0.2315
  - plano_real_poco_movimiento: n=3, dur=4.404s, prop=0.3037
  - movimiento_fisico_producto: n=7, dur=8.872s, prop=0.6119
  - movimiento_humano: n=9, dur=11.899s, prop=0.8206
  - campos_derivados≈54, no_recuperables≈0
- **claude**: hallazgos_orig=12, antes_filtro=6, segmentos=12, inconsistencias=0
  - diapositivas: n=5, dur=3.413s, prop=0.2354
  - movimiento_fisico_producto: n=8, dur=8.313s, prop=0.5733
  - movimiento_humano: n=12, dur=13.452s, prop=0.9277
  - campos_derivados≈72, no_recuperables≈0

### `2a31cf095a32951b0e232c156b2ad92d` — 2a31cf095a32951b0e232c156b2ad92d.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=10, antes_filtro=0, segmentos=10, inconsistencias=4
  - fotografia_fija: n=3, dur=3.1s, prop=0.2183
  - congelamientos: n=1, dur=2.608s, prop=0.1837
  - plano_real_poco_movimiento: n=2, dur=2.204s, prop=0.1552
  - movimiento_fisico_producto: n=6, dur=7.812s, prop=0.5502
  - movimiento_humano: n=10, dur=13.072s, prop=0.9206
  - campos_derivados≈60, no_recuperables≈0
- **claude**: hallazgos_orig=10, antes_filtro=7, segmentos=10, inconsistencias=0
  - diapositivas: n=3, dur=3.653s, prop=0.2573
  - movimiento_humano: n=10, dur=14.199s, prop=1.0
  - campos_derivados≈60, no_recuperables≈0

### `3a9500ad9987404649a033d9ac05f386` — 3a9500ad9987404649a033d9ac05f386.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=8, antes_filtro=0, segmentos=8, inconsistencias=2
  - fotografia_fija: n=2, dur=3.225s, prop=0.2455
  - movimiento_fisico_producto: n=2, dur=2.598s, prop=0.1977
  - campos_derivados≈40, no_recuperables≈8
- **claude**: hallazgos_orig=9, antes_filtro=9, segmentos=9, inconsistencias=4
  - movimiento_fisico_producto: n=2, dur=2.543s, prop=0.1936
  - campos_derivados≈54, no_recuperables≈0

### `4f0e309c655ffa9ba4a9cdf82cb7572f` — 4f0e309c655ffa9ba4a9cdf82cb7572f.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=7, antes_filtro=0, segmentos=7, inconsistencias=0
  - fotografia_fija: n=2, dur=4.235s, prop=0.282
  - plano_real_poco_movimiento: n=2, dur=3.8s, prop=0.253
  - movimiento_fisico_producto: n=3, dur=5.969s, prop=0.3975
  - movimiento_humano: n=7, dur=14.108s, prop=0.9395
  - campos_derivados≈42, no_recuperables≈0
- **claude**: hallazgos_orig=9, antes_filtro=6, segmentos=9, inconsistencias=0
  - diapositivas: n=3, dur=4.8s, prop=0.32
  - movimiento_humano: n=9, dur=15.0s, prop=1.0
  - campos_derivados≈54, no_recuperables≈0

### `53753fd2a49429666ca9aa2e2ec68243` — 53753fd2a49429666ca9aa2e2ec68243.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=9, antes_filtro=0, segmentos=9, inconsistencias=0
  - fotografia_fija: n=3, dur=6.009s, prop=0.4001
  - plano_real_poco_movimiento: n=3, dur=3.599s, prop=0.2397
  - movimiento_fisico_producto: n=3, dur=3.008s, prop=0.2003
  - movimiento_humano: n=9, dur=13.703s, prop=0.9125
  - campos_derivados≈54, no_recuperables≈0
- **claude**: hallazgos_orig=13, antes_filtro=9, segmentos=13, inconsistencias=5
  - diapositivas: n=2, dur=3.017s, prop=0.2009
  - movimiento_fisico_producto: n=3, dur=4.368s, prop=0.2909
  - movimiento_humano: n=13, dur=14.48s, prop=0.9642
  - campos_derivados≈78, no_recuperables≈0

### `5c44baf3eb4e2b892d7ff78283529035` — 5c44baf3eb4e2b892d7ff78283529035.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=9, antes_filtro=0, segmentos=9, inconsistencias=0
  - fotografia_fija: n=2, dur=3.233s, prop=0.258
  - plano_real_poco_movimiento: n=5, dur=6.062s, prop=0.4838
  - movimiento_fisico_producto: n=2, dur=2.922s, prop=0.2332
  - movimiento_humano: n=9, dur=12.321s, prop=0.9834
  - campos_derivados≈41, no_recuperables≈7
- **claude**: hallazgos_orig=9, antes_filtro=9, segmentos=9, inconsistencias=0
  - diapositivas: n=9, dur=12.32s, prop=0.9833
  - campos_derivados≈54, no_recuperables≈0

### `72fbd508152e6ecfa73a1754ae93a460` — 72fbd508152e6ecfa73a1754ae93a460.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=9, antes_filtro=0, segmentos=9, inconsistencias=2
  - fotografia_fija: n=1, dur=2.5s, prop=0.1665
  - plano_real_poco_movimiento: n=6, dur=8.377s, prop=0.5578
  - movimiento_fisico_producto: n=5, dur=6.021s, prop=0.4009
  - movimiento_humano: n=9, dur=12.912s, prop=0.8598
  - campos_derivados≈54, no_recuperables≈0
- **claude**: hallazgos_orig=11, antes_filtro=4, segmentos=11, inconsistencias=0
  - diapositivas: n=10, dur=14.017s, prop=0.9334
  - congelamientos: n=1, dur=1.0s, prop=0.0666
  - movimiento_fisico_producto: n=7, dur=10.321s, prop=0.6873
  - movimiento_humano: n=1, dur=1.5s, prop=0.0999
  - campos_derivados≈66, no_recuperables≈0

### `7684497442854718740` — 7684497442854718740.mp4

- Grupo afirmado (meta local): `penalizado_afirmado`
- Moderación registrada (aviso usuario / inventario): producto=CURREN 8106, estado_fuente=disponible. No es dictamen API de TikTok.
- **openai**: hallazgos_orig=9, antes_filtro=0, segmentos=9, inconsistencias=4
  - fotografia_fija: n=4, dur=4.882s, prop=0.3656
  - plano_real_poco_movimiento: n=2, dur=3.964s, prop=0.2968
  - movimiento_fisico_producto: n=2, dur=3.964s, prop=0.2968
  - movimiento_humano: n=9, dur=12.08s, prop=0.9045
  - campos_derivados≈54, no_recuperables≈0
- **claude**: hallazgos_orig=12, antes_filtro=6, segmentos=12, inconsistencias=3
  - diapositivas: n=1, dur=0.834s, prop=0.0624
  - movimiento_fisico_producto: n=1, dur=1.048s, prop=0.0785
  - movimiento_humano: n=12, dur=13.045s, prop=0.9768
  - campos_derivados≈72, no_recuperables≈0

### `7687468644309208341` — 7687468644309208341.mp4

- Grupo afirmado (meta local): `penalizado_afirmado`
- Moderación registrada (aviso usuario / inventario): producto=CURREN 9068, estado_fuente=disponible. No es dictamen API de TikTok.
- **openai**: hallazgos_orig=8, antes_filtro=0, segmentos=8, inconsistencias=0
  - fotografia_fija: n=2, dur=1.957s, prop=0.1305
  - plano_real_poco_movimiento: n=3, dur=3.908s, prop=0.2605
  - movimiento_fisico_producto: n=3, dur=2.509s, prop=0.1673
  - campos_derivados≈48, no_recuperables≈0
- **claude**: hallazgos_orig=10, antes_filtro=10, segmentos=10, inconsistencias=1
  - movimiento_fisico_producto: n=1, dur=2.0s, prop=0.1333
  - campos_derivados≈60, no_recuperables≈0

### `7688988842359049492` — 7688988842359049492.mp4

- Grupo afirmado (meta local): `penalizado_afirmado`
- Moderación registrada (aviso usuario / inventario): producto=CURREN 8427, estado_fuente=disponible. No es dictamen API de TikTok.
- **openai**: hallazgos_orig=10, antes_filtro=0, segmentos=10, inconsistencias=2
  - fotografia_fija: n=2, dur=2.878s, prop=0.212
  - congelamientos: n=1, dur=0.94s, prop=0.0693
  - plano_real_poco_movimiento: n=3, dur=2.878s, prop=0.212
  - movimiento_fisico_producto: n=4, dur=5.392s, prop=0.3973
  - movimiento_humano: n=10, dur=13.156s, prop=0.9693
  - campos_derivados≈60, no_recuperables≈0
- **claude**: hallazgos_orig=14, antes_filtro=11, segmentos=14, inconsistencias=0
  - diapositivas: n=2, dur=0.835s, prop=0.0615
  - campos_derivados≈84, no_recuperables≈0

### `7694527491192540436` — 7694527491192540436.mp4

- Grupo afirmado (meta local): `penalizado_afirmado`
- Moderación registrada (aviso usuario / inventario): producto=CURREN 9079, estado_fuente=disponible. No es dictamen API de TikTok.
- **openai**: hallazgos_orig=7, antes_filtro=0, segmentos=7, inconsistencias=2
  - fotografia_fija: n=2, dur=6.0s, prop=0.4
  - plano_real_poco_movimiento: n=3, dur=4.7s, prop=0.3133
  - movimiento_fisico_producto: n=4, dur=6.4s, prop=0.4267
  - movimiento_humano: n=7, dur=14.7s, prop=0.98
  - campos_derivados≈42, no_recuperables≈0
- **claude**: hallazgos_orig=11, antes_filtro=10, segmentos=11, inconsistencias=3
  - movimiento_fisico_producto: n=1, dur=0.9s, prop=0.06
  - campos_derivados≈55, no_recuperables≈11

### `7696010953292303637` — 7696010953292303637.mp4

- Grupo afirmado (meta local): `penalizado_afirmado`
- Moderación registrada (aviso usuario / inventario): producto=CURREN 8445, estado_fuente=disponible. No es dictamen API de TikTok.
- **openai**: hallazgos_orig=7, antes_filtro=0, segmentos=7, inconsistencias=4
  - fotografia_fija: n=3, dur=4.857s, prop=0.3234
  - movimiento_humano: n=7, dur=15.017s, prop=1.0
  - campos_derivados≈42, no_recuperables≈0
- **claude**: hallazgos_orig=9, antes_filtro=0, segmentos=9, inconsistencias=4
  - fotografia_fija: n=2, dur=2.857s, prop=0.1903
  - diapositivas: n=1, dur=4.517s, prop=0.3008
  - plano_real_poco_movimiento: n=1, dur=0.408s, prop=0.0272
  - movimiento_fisico_producto: n=7, dur=12.695s, prop=0.8454
  - movimiento_humano: n=9, dur=14.46s, prop=0.9629
  - campos_derivados≈54, no_recuperables≈0

### `87133ec32c29bc3f47d4faa250f8fa65` — 87133ec32c29bc3f47d4faa250f8fa65.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=7, antes_filtro=0, segmentos=7, inconsistencias=2
  - fotografia_fija: n=1, dur=1.0s, prop=0.0666
  - congelamientos: n=1, dur=1.0s, prop=0.0666
  - plano_real_poco_movimiento: n=1, dur=1.0s, prop=0.0666
  - movimiento_fisico_producto: n=5, dur=9.029s, prop=0.6013
  - movimiento_humano: n=7, dur=12.912s, prop=0.8598
  - campos_derivados≈42, no_recuperables≈0
- **claude**: hallazgos_orig=11, antes_filtro=1, segmentos=11, inconsistencias=0
  - diapositivas: n=6, dur=7.134s, prop=0.4751
  - movimiento_fisico_producto: n=9, dur=10.395s, prop=0.6922
  - movimiento_humano: n=11, dur=13.278s, prop=0.8842
  - campos_derivados≈66, no_recuperables≈0

### `87a92295413dc441eff85a33f4ef617f` — 87a92295413dc441eff85a33f4ef617f.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=8, antes_filtro=0, segmentos=8, inconsistencias=0
  - fotografia_fija: n=1, dur=2.16s, prop=0.1438
  - plano_real_poco_movimiento: n=4, dur=5.187s, prop=0.3454
  - movimiento_fisico_producto: n=5, dur=6.647s, prop=0.4426
  - movimiento_humano: n=8, dur=12.864s, prop=0.8566
  - campos_derivados≈48, no_recuperables≈0
- **claude**: hallazgos_orig=12, antes_filtro=8, segmentos=12, inconsistencias=1
  - diapositivas: n=3, dur=4.874s, prop=0.3246
  - movimiento_humano: n=12, dur=13.76s, prop=0.9163
  - campos_derivados≈72, no_recuperables≈0

### `bd5189595efff51ba386dc80bbdfa77f` — bd5189595efff51ba386dc80bbdfa77f.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=8, antes_filtro=0, segmentos=8, inconsistencias=0
  - fotografia_fija: n=1, dur=1.148s, prop=0.0883
  - plano_real_poco_movimiento: n=4, dur=7.311s, prop=0.5624
  - movimiento_fisico_producto: n=5, dur=6.073s, prop=0.4672
  - movimiento_humano: n=8, dur=12.081s, prop=0.9293
  - campos_derivados≈48, no_recuperables≈0
- **claude**: hallazgos_orig=8, antes_filtro=7, segmentos=8, inconsistencias=1
  - diapositivas: n=7, dur=10.287s, prop=0.7913
  - congelamientos: n=1, dur=2.608s, prop=0.2006
  - movimiento_fisico_producto: n=1, dur=2.295s, prop=0.1765
  - campos_derivados≈48, no_recuperables≈0

### `d4eef6fa831aa2136f10b5dd8275c15d` — d4eef6fa831aa2136f10b5dd8275c15d.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=8, antes_filtro=0, segmentos=8, inconsistencias=0
  - fotografia_fija: n=1, dur=1.461s, prop=0.0973
  - congelamientos: n=1, dur=2.496s, prop=0.1662
  - plano_real_poco_movimiento: n=5, dur=8.318s, prop=0.5539
  - movimiento_fisico_producto: n=5, dur=9.314s, prop=0.6202
  - movimiento_humano: n=8, dur=13.575s, prop=0.904
  - campos_derivados≈48, no_recuperables≈0
- **claude**: hallazgos_orig=12, antes_filtro=7, segmentos=12, inconsistencias=1
  - diapositivas: n=4, dur=2.124s, prop=0.1414
  - movimiento_humano: n=12, dur=13.449s, prop=0.8956
  - campos_derivados≈72, no_recuperables≈0

### `e606325d753bff555d876f8610959e38` — e606325d753bff555d876f8610959e38.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=10, antes_filtro=0, segmentos=10, inconsistencias=1
  - plano_real_poco_movimiento: n=5, dur=5.436s, prop=0.3775
  - movimiento_fisico_producto: n=4, dur=5.425s, prop=0.3768
  - movimiento_humano: n=10, dur=13.782s, prop=0.9571
  - campos_derivados≈60, no_recuperables≈0
- **claude**: hallazgos_orig=12, antes_filtro=4, segmentos=12, inconsistencias=0
  - diapositivas: n=4, dur=4.144s, prop=0.2878
  - congelamientos: n=1, dur=0.939s, prop=0.0652
  - movimiento_humano: n=12, dur=13.496s, prop=0.9373
  - campos_derivados≈72, no_recuperables≈0

### `e9a918652cbee53787952a2d76b94988` — e9a918652cbee53787952a2d76b94988.mp4

- Grupo afirmado (meta local): `aprobado_afirmado`
- **openai**: hallazgos_orig=9, antes_filtro=0, segmentos=9, inconsistencias=2
  - fotografia_fija: n=2, dur=3.636s, prop=0.2421
  - plano_real_poco_movimiento: n=3, dur=4.5s, prop=0.2997
  - movimiento_fisico_producto: n=3, dur=4.412s, prop=0.2938
  - movimiento_humano: n=9, dur=13.695s, prop=0.912
  - campos_derivados≈54, no_recuperables≈0
- **claude**: hallazgos_orig=12, antes_filtro=5, segmentos=12, inconsistencias=0
  - diapositivas: n=12, dur=14.952s, prop=0.9957
  - movimiento_humano: n=12, dur=14.952s, prop=0.9957
  - campos_derivados≈72, no_recuperables≈0

## Limitaciones

- Sin rellamada a modelos: `tipo_visual` y niveles de movimiento pueden quedar `indeterminado`.
- Derivaciones desde narrativa/booleanos legacy están marcadas en `provenance`.
- TRUE/FALSE y avisos de penalización son afirmaciones locales, no evidencia oficial de TikTok.
- Este informe no afirma que el detector predice la moderación de TikTok.
- Marco 2.0.0 y umbrales de producción no se modificaron.
