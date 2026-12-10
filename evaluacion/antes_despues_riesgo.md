# Antes y despues del riesgo global

Misma ruta que la linea base: `POST /api/videos` y `POST /api/videos/{id}/analyze`, `AI_PROVIDER=none`, umbrales por defecto, sin fotos de referencia. El riesgo es mayor cuanto peor. Seguridad = 100 − riesgo.

La corrida anterior esta en el paquete de linea base del 10 de diciembre de 2026. Esta corrida usa el codigo de esta rama.

## Distribucion

| grupo | momento | riesgo min / max / avg / mediana | seguridad min / max / avg / mediana |
|---|---|---|---|
| TRUE | antes | 0.0 / 52.17 / 19.6 / 7.94 | 47.83 / 100.0 / 80.4 / 92.06 |
| TRUE | despues | 0.0 / 16.01 / 8.53 / 7.94 | 83.99 / 100.0 / 91.47 / 92.06 |
| FALSE | antes | 2.94 / 55.0 / 36.63 / 41.74 | 45.0 / 97.06 / 63.37 / 58.26 |
| FALSE | despues | 100.0 / 100.0 / 100.0 / 100.0 | 0.0 / 0.0 / 0.0 / 0.0 |

AUC del riesgo (P(FALSE>TRUE)): antes 0.715, despues 1.0.

Meta pedida: los 13 TRUE con seguridad > 80 (riesgo < 20) y los 5 FALSE con seguridad < 50 (riesgo > 50).

- Antes: TRUE que no llegan 5/13, FALSE que no llegan 3/5.
- Despues: TRUE que no llegan 0/13, FALSE que no llegan 0/5.

## Por video

| id | archivo | riesgo antes | seguridad antes | riesgo despues | seguridad despues | pose (pares) | mano (pares) | presentador real |
|---|---|---:|---:|---:|---:|---|---|---|
| false_01 | `7684497442854718740.mp4` | 41.74 | 58.26 | 100.00 | 0.00 | 0.0294 (6) | 0.0108 (8) | False |
| false_02 | `7687468644309208341.mp4` | 52.17 | 47.83 | 100.00 | 0.00 | 0.0856 (6) | 0.0 (0) | False |
| false_03 | `7688988842359049492.mp4` | 2.94 | 97.06 | 100.00 | 0.00 | 0.0 (0) | 0.0 (0) | False |
| false_04 | `7694527491192540436.mp4` | 55.00 | 45.00 | 100.00 | 0.00 | 0.0419 (11) | 0.0118 (9) | False |
| false_05 | `7696010953292303637.mp4` | 31.30 | 68.70 | 100.00 | 0.00 | 0.0 (0) | 0.0 (0) | False |
| true_01 | `2a31cf095a32951b0e232c156b2ad92d.mp4` | 6.11 | 93.89 | 6.11 | 93.89 | 0.0995 (7) | 0.0144 (3) | True |
| true_02 | `3a9500ad9987404649a033d9ac05f386.mp4` | 31.30 | 68.70 | 9.05 | 90.95 | 0.2614 (4) | 0.0121 (5) | True |
| true_03 | `4f0e309c655ffa9ba4a9cdf82cb7572f.mp4` | 2.94 | 97.06 | 2.94 | 97.06 | 0.0952 (6) | 0.0193 (10) | True |
| true_04 | `5c44baf3eb4e2b892d7ff78283529035.mp4` | 36.52 | 63.48 | 13.63 | 86.37 | 0.0957 (6) | 0.0 (0) | True |
| true_05 | `28cde7bc28dd029accf010fffcb11a52.mp4` | 7.94 | 92.06 | 7.94 | 92.06 | 0.0945 (5) | 0.0109 (4) | True |
| true_06 | `72fbd508152e6ecfa73a1754ae93a460.mp4` | 41.74 | 58.26 | 10.88 | 89.12 | 0.1155 (14) | 0.0191 (10) | True |
| true_07 | `87a92295413dc441eff85a33f4ef617f.mp4` | 46.95 | 53.05 | 16.01 | 83.99 | 0.1613 (1) | 0.0247 (7) | True |
| true_08 | `53753fd2a49429666ca9aa2e2ec68243.mp4` | 2.94 | 97.06 | 2.94 | 97.06 | 0.4395 (3) | 0.2139 (3) | True |
| true_09 | `87133ec32c29bc3f47d4faa250f8fa65.mp4` | 0.00 | 100.00 | 0.00 | 100.00 | 0.1351 (6) | 0.0179 (5) | True |
| true_10 | `bd5189595efff51ba386dc80bbdfa77f.mp4` | 7.64 | 92.36 | 7.64 | 92.36 | 0.1022 (7) | 0.0273 (5) | True |
| true_11 | `d4eef6fa831aa2136f10b5dd8275c15d.mp4` | 52.17 | 47.83 | 15.26 | 84.74 | 0.2086 (4) | 0.0233 (3) | True |
| true_12 | `e9a918652cbee53787952a2d76b94988.mp4` | 10.88 | 89.12 | 10.88 | 89.12 | 0.14 (4) | 0.0277 (5) | True |
| true_13 | `e606325d753bff555d876f8610959e38.mp4` | 7.64 | 92.36 | 7.64 | 92.36 | 0.2007 (1) | 0.0152 (6) | True |

## Honestidad del corte (deja-uno-fuera)

El corte fijo de la pose es 0,09, con al menos dos pares dentro del mismo plano. Un solo par cuenta desde 0,15. La mano cuenta desde 0,15 con dos pares. Esos numeros salieron del hueco medido en estos 18 videos: los penalizados con presentador quieto quedan cerca de 0,03 y los aceptados en 0,09 o mas. El penalizado mas alto (`false_02`) midio 0,086.

Dejar uno fuera y poner el corte en el punto medio entre la mediana mas baja de los TRUE restantes y la mas alta de los FALSE restantes (solo videos con al menos dos pares de pose):

Con el corte fijo de 0,09, los 18 quedan del lado que les corresponde. Si se recalcula el corte sin cada video, falla uno:

- `false_02` es FALSE y su pose es 0,0856. Sin ese video, el punto medio entre el TRUE mas bajo que queda (0,0945) y el FALSE mas alto que queda (0,0419) baja a 0,068. Con ese corte, `false_02` se leería como presentador real, el piso de fotograma fijo no se aplicaría y el bucle corto dejaría de fijar el riesgo. El 100 de esta corrida depende de que 0,0856 siga por debajo de 0,09.

Eso no es una validacion con videos nuevos. Un anuncio distinto puede caer en el hueco. Los cinco penalizados salen en 100 porque casi todo el video es una foto o un plano congelado y no hay movimiento de presentador dentro del plano, no porque el piso este clavado en 100. El informe no aprueba el video y no afirma una sancion de TikTok.

Los informes crudos de esta corrida estan en `evaluacion/despues_true/raw_reports.json` y `evaluacion/despues_false/raw_reports.json`.

