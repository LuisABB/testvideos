# Comparación de características

Detector de referencia 2.0.0. Esta comparación no modifica sus umbrales.

TRUE y FALSE son las carpetas del dataset. No se leen como aprobación ni como sanción.

Videos leídos: 18. TRUE: 13. FALSE: 5.
La matriz recalculada desde video_features.csv coincide con confusion_matrix.csv y con validation_results.json.
Sensibilidad sobre carpeta FALSE: 0.8. Especificidad sobre carpeta TRUE: 0.6154. Precisión de alertas: 0.4444.

Con 18 videos las medianas se mueven si entra o sale un solo archivo. Una diferencia de medianas no demuestra una causa.

## Distribución

- tramo_quieto_max_s: TRUE n=13 mediana 1.043 (p25 0.835, p75 1.085); FALSE n=5 mediana 0.0 (p25 0.0, p75 0.0). Ausentes TRUE 0, FALSE 0.
- proporcion_baja_variacion: TRUE n=13 mediana 0.097 (p25 0.072, p75 0.125); FALSE n=5 mediana 0.0 (p25 0.0, p75 0.069). Ausentes TRUE 0, FALSE 0.
- proporcion_fotogramas_repetidos: TRUE n=13 mediana 0.077 (p25 0.0, p75 0.097); FALSE n=5 mediana 0.0 (p25 0.0, p75 0.032). Ausentes TRUE 0, FALSE 0.
- bucle: TRUE n=13 mediana 0.0 (p25 0.0, p75 1.0); FALSE n=5 mediana 1.0 (p25 1.0, p75 1.0). Ausentes TRUE 0, FALSE 0.
- transiciones: TRUE n=13 mediana 7.0 (p25 6.0, p75 8.0); FALSE n=5 mediana 8.0 (p25 6.0, p75 8.0). Ausentes TRUE 0, FALSE 0.
- cambios_centro: TRUE n=13 mediana 0.0 (p25 0.0, p75 0.0); FALSE n=5 mediana 0.0 (p25 0.0, p75 0.0). Ausentes TRUE 0, FALSE 0.

## Conteos descriptivos

Estos cortes solo describen el lote. No se copian a Ajustes.

- tramo quieto ≥ 1,2 s: TRUE 3/13, FALSE 1/5. TRUE con el patrón: 3. FALSE sin el patrón: 4.
- baja variación ≥ 0,12: TRUE 5/13, FALSE 1/5. TRUE con el patrón: 5. FALSE sin el patrón: 4.
- fotogramas repetidos ≥ 0,10: TRUE 3/13, FALSE 1/5. TRUE con el patrón: 3. FALSE sin el patrón: 4.
- bucle medido: TRUE 6/13, FALSE 4/5. TRUE con el patrón: 6. FALSE sin el patrón: 1.
- 8 o más cortes: TRUE 4/13, FALSE 3/5. TRUE con el patrón: 4. FALSE sin el patrón: 2.
- cambio de centro: TRUE 0/13, FALSE 1/5. TRUE con el patrón: 0. FALSE sin el patrón: 4.

## Combinaciones

- bucle y tramo quieto ≥ 1,2 s: TRUE 1/13, FALSE 0/5. TRUE con el patrón: 1. FALSE sin el patrón: 5.
- bucle sin tramo quieto ≥ 1,2 s: TRUE 5/13, FALSE 4/5. TRUE con el patrón: 5. FALSE sin el patrón: 1.
- tramo quieto ≥ 1,2 s sin bucle: TRUE 2/13, FALSE 1/5. TRUE con el patrón: 2. FALSE sin el patrón: 4.

El tramo quieto y la baja variación tienen mediana más alta en TRUE. El bucle tiene mediana más alta en FALSE y también aparece en TRUE. El cambio de centro aparece en un solo video.

## Caso con resultado indicado

`87a92295413dc441eff85a33f4ef617f.mp4` mide un tramo quieto de 1.878 s y un riesgo global de 46.95.
La carpeta de ese archivo sigue siendo la etiqueta original. El resultado de TikTok usado aquí es el indicado para esta evaluación, no un campo leído del video.
