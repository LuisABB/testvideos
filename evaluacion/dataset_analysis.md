# Evaluación del dataset TRUE / FALSE

TRUE y FALSE son etiquetas asignadas en estas carpetas. No se han verificado como aprobación o rechazo oficiales de TikTok.

Versión del detector: 2.0.0. Semilla: 20261022.

## Inventario

- Archivos registrados: 18. TRUE: 13. FALSE: 5.
- Legibles y compatibles con Marco (MP4, MOV, WebM): 18.
- Con error o formato no reconocido: 0.
- Tamaño total: 11285593 bytes.
- Duplicados exactos: 0 archivos dentro de grupos. Parecidos visuales: 0 archivos.

Ningún archivo se omitió del CSV. Un corte de escena no se cuenta como movimiento del producto. Una métrica visual no demuestra por sí sola una infracción.

## Comparación

Videos con métricas: TRUE 13, FALSE 5.
Variables con mayor separación de medianas respecto a su dispersión: baja_variacion_s, tramo_quieto_max_s, bucle, proporcion_baja_variacion, gravedad_visual, riesgo_visual, proporcion_fotogramas_repetidos, segmentos_congelados, silencio_s, proporcion_silencio.

La separación es `|mediana FALSE − mediana TRUE| / (rango intercuartílico de ambos + un épsilon)`. El signo importa: un valor negativo quiere decir que la mediana de FALSE es más baja que la de TRUE. No es una prueba de que la variable cause una sanción.

Dirección de la diferencia (mediana FALSE menos mediana TRUE):

- baja_variacion_s: -1.043. TRUE queda por encima.
- tramo_quieto_max_s: -1.043. TRUE queda por encima.
- bucle: 1.0. FALSE queda por encima.
- proporcion_baja_variacion: -0.097. TRUE queda por encima.
- gravedad_visual: 41.74. FALSE queda por encima.
- riesgo_visual: 28.24. FALSE queda por encima.
- proporcion_fotogramas_repetidos: -0.077. TRUE queda por encima.
- segmentos_congelados: -1.0. TRUE queda por encima.
- silencio_s: -0.64. TRUE queda por encima.
- proporcion_silencio: -0.0425. TRUE queda por encima.

## Lectura de este lote

En estas carpetas la mediana del tramo quieto es más alta en TRUE que en FALSE. Una regla que solo mire segundos estáticos tiende a marcar videos de TRUE y a dejar fuera varios de FALSE.

FALSE con un bucle medido: 4. FALSE con un tramo quieto de al menos 1,2 s: 1.
El detector actual no alerta en 1 video de FALSE y sí alerta en 5 videos de TRUE.
La regla sombra, ajustada solo con tramo quieto y proporción de baja variación, no mejora esa detección al dejar cada video fuera de su propio ajuste. Por eso no se copia a Ajustes.

El OCR de este lote lee seis instantes de cada video. Un texto breve puede no aparecer en la muestra.

## Validación

Validación cruzada dejando fuera un grupo cada vez. Un grupo reúne duplicados exactos y parecidos visuales para que una versión no caiga en el entrenamiento y en la prueba. En cada pliegue se elige el par (tramo quieto máximo, proporción de baja variación) con mejor índice de Youden dentro de una rejilla fija. El desempate prefiere más especificidad y, después, umbrales más altos. La presentación de fotos dispara la alerta sombra sin entrar en la rejilla. No hay un tercer conjunto de prueba: el tamaño no da para partir en entrenamiento, validación y prueba independientes.

Con este tamaño, y con dos videos que ya se habían inspeccionado al revisar la fórmula, las tasas no estiman el comportamiento ante videos nuevos ni ante una sanción futura de TikTok. Sirven para ver cómo se separan estas carpetas.

Alerta visual actual: sensibilidad FALSE 0.8, especificidad TRUE 0.6154, precisión 0.4444. Intervalo de sensibilidad al 95 %: [0.3755, 0.9638].

Alerta sombra, fuera de cada grupo: sensibilidad 0.0, especificidad 0.8462, precisión 0.0.

Propuesta no aplicada: tramo quieto >= 1.6 s o proporción de baja variación >= 0.35, o patrón de presentación. Los umbrales de Ajustes no se modificaron.

Estas tasas no predicen sanciones futuras.
