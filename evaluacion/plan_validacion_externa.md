# Plan de validación externa

Este experimento distingue las etiquetas de carpeta. No predice sanciones de TikTok Shop.

La auditoría de las 18 filas coincide con los archivos históricos: True.
Los umbrales de producción no se modificaron. No se entrenó un modelo para sustituir al detector 2.0.0.

## Caso aceptado, fuera del ajuste

El único video con tramo quieto 1.878 s y riesgo global 46.95 es `87a92295413dc441eff85a33f4ef617f.mp4`.
Quien encargó esta evaluación lo indicó como aceptado por TikTok Shop. La base local de Marco no tiene ese resultado guardado, así que no se presenta como un registro oficial exportado del archivo.
No entró en ningún entrenamiento ni en la elección de umbrales. Cada modelo se ajustó con los otros 17 y se aplicó una sola vez a este video.

### Por qué el riesgo global queda en 46,95

La gravedad técnica de un tramo es `min(100, duración / sat_hold_s × 100)` con `sat_hold_s` = 4.
1.878 / 4 × 100 = 46.95. Esa cifra es la gravedad del tramo, no una probabilidad de incumplimiento.
La suma de componentes visuales guardada es 27.21: el tramo aporta como máximo `min(1.878/4, 1) × 35` y la proporción de baja variación aporta sobre el peso 25.
El riesgo visual mostrado es el máximo entre esa suma y la gravedad técnica. 46,95 es mayor que la suma, así que el riesgo visual queda en 46,95.
El riesgo global no baja de la gravedad visual máxima. Por eso el 46,95 también queda como riesgo global, aunque el promedio de módulos sea menor.
La categoría usa la suma de componentes, no ese máximo. 1,88 s está por debajo de `high_hold_s` = 3, así que el tramo no abre por sí solo la categoría de riesgo alto.
La detección del segmento estático y la cifra de riesgo son dos lecturas distintas. Ninguna de las dos documenta la decisión de TikTok.

Predicción externa, sin volver a ajustar:

- detector_2.0.0: alerta.
- umbral_tramo_quieto_max_s: sin alerta.
- umbral_proporcion_baja_variacion: sin alerta.
- umbral_proporcion_fotogramas_repetidos: sin alerta.
- umbral_bucle: sin alerta.
- umbral_transiciones: sin alerta.
- umbral_cambios_centro: sin alerta.
- regla_bucle_o_quieto: sin alerta.
- logistica_seis_senales: sin alerta.
- mejor_senal_en_entrenamiento: sin alerta.

## Validación usada para comparar

Dejando un video fuera en cada iteración, sobre los 17 archivos que no son el caso aceptado. La señal y el umbral de cada pliegue salen solo del entrenamiento de ese pliegue.
El detector fijo, en esos 17, tiene sensibilidad 0.8, especificidad 0.6667 y precisión 0.5.
Esas tasas son inestables: hay 5 videos en la carpeta FALSE y los intervalos del lote completo ya van, en sensibilidad, de 0,38 a 0,96.

Veces que cada señal ganó el pliegue de la regla simple: proporcion_baja_variacion 1, tramo_quieto_max_s 16.

## Qué merece otra prueba

En los 17 videos, `umbral_tramo_quieto_max_s` tuvo Youden 0.55 y el detector 0.4667. Sensibilidad 0.8, especificidad 0.75. La regla de tramo quieto elegida dentro de los pliegues fue: tramo_quieto_max_s ≤ 0.0. Esa dirección alerta cuando el tramo es corto, no cuando es largo, así que no respalda usar la quietud como señal de la carpeta FALSE. La prueba adicional que sí queda abierta es medir la duración del bucle, aparte del indicador sí/no, en videos nuevos y con el resultado de TikTok guardado fuera del MP4. No se cambia el detector con el Youden de estos 17.
El tramo quieto no pasa a producción: en las carpetas su mediana es más alta en TRUE, y el caso indicado como aceptado llega a riesgo 46,95 por un tramo de 1,88 s.
Ninguna tasa de este archivo sustituye al detector 2.0.0. Hace falta otro lote, con el resultado de TikTok guardado aparte, antes de probar una señal en sombra.
