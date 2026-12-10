# Auditoría del dataset TRUE / FALSE

Detector 2.0.0. Los videos originales no se modifican y los umbrales de Ajustes no se cambian.

## De dónde sale la etiqueta

Marco asigna TRUE o FALSE según la carpeta del archivo (`dataset_eval.discover`). No hay una llamada a un sistema de TikTok en ese código.

Cada MP4 revisado trae `comment=vid:…` y `aigc_info`. Valores de aigc_info en este lote: {'{"aigc_label_type":0}': 18}. Ese campo es el mismo en ambas carpetas, así que no es la etiqueta TRUE/FALSE.

El contenedor no documenta si la carpeta significa aprobación, rechazo, sanción u otra clasificación. La etiqueta se conserva tal como está en el directorio. En la base local, el resultado de moderación anotado a mano sigue en pendiente o no existe para la mayoría de estos archivos.

## Tamaño

Filas de auditoría: 18. TRUE: 13. FALSE: 5.
Dieciocho videos de unos 15 segundos no bastan para estimar decisiones futuras de moderación.

## Clase positiva de las tasas ya publicadas

En las tasas ya calculadas, la clase positiva es la etiqueta de carpeta FALSE y la alerta de Marco es la predicción. Es una convención para comparar columnas. El archivo no dice que FALSE sea un rechazo ni que TRUE sea una aprobación.

Carpeta FALSE con alerta visual de Marco: 4.
Carpeta FALSE sin esa alerta: 1.
Carpeta TRUE con alerta visual de Marco: 5.
Carpeta TRUE sin esa alerta: 8.

Esas cuatro cifras son la matriz. No dicen que la alerta haya causado la carpeta ni al revés.

## Tasas ya calculadas, sin cambiar umbrales

Detector 2.0.0: sensibilidad 0.8 (intervalo 95 % [0.3755, 0.9638]), especificidad 0.6154 (intervalo 95 % [0.3552, 0.8229]), precisión de alertas 0.4444, falsos positivos 5, falsos negativos 1.
Regla sombra, cada video fuera de su pliegue: sensibilidad 0.0 (intervalo 95 % [0.0, 0.4345]), especificidad 0.8462 (intervalo 95 % [0.5776, 0.9567]), precisión de alertas 0.0, falsos positivos 2, falsos negativos 5.
Propuesta vista sobre el lote completo, no independiente: sensibilidad 0.2 (intervalo 95 % [0.0362, 0.6245]), especificidad 0.8462 (intervalo 95 % [0.5776, 0.9567]), precisión de alertas 0.3333, falsos positivos 2, falsos negativos 4.

Sensibilidad = aciertos sobre la carpeta FALSE. Especificidad = no alertas sobre la carpeta TRUE. Precisión = alertas que caen en FALSE, divididas por todas las alertas. Si una carpeta tiene cero videos, la tasa correspondiente queda sin calcular.

## Patrones

- tramo_quieto_al_menos_1_2s: TRUE 3/13, FALSE 1/5. Excepciones: TRUE sin el patrón: 10. FALSE sin el patrón: 4. Solidez baja: 18 videos y una sola fuente de carpetas.
- bucle_medido: TRUE 6/13, FALSE 4/5. Excepciones: TRUE sin el patrón: 7. FALSE sin el patrón: 1. Solidez baja: 18 videos y una sola fuente de carpetas.
- cambio_de_centro: TRUE 0/13, FALSE 1/5. Excepciones: TRUE sin el patrón: 13. FALSE sin el patrón: 4. Solidez baja: 18 videos y una sola fuente de carpetas.
- error_de_texto: TRUE 0/13, FALSE 0/5. Excepciones: TRUE sin el patrón: 13. FALSE sin el patrón: 5. Solidez baja: 18 videos y una sola fuente de carpetas.
- pantalla_negra: TRUE 2/13, FALSE 0/5. Excepciones: TRUE sin el patrón: 11. FALSE sin el patrón: 5. Solidez baja: 18 videos y una sola fuente de carpetas.
- zoom: TRUE 0/13, FALSE 0/5. Excepciones: TRUE sin el patrón: 13. FALSE sin el patrón: 5. Solidez baja: 18 videos y una sola fuente de carpetas.
- presentacion: TRUE 0/13, FALSE 0/5. Excepciones: TRUE sin el patrón: 13. FALSE sin el patrón: 5. Solidez baja: 18 videos y una sola fuente de carpetas.
- fotogramas_repetidos_al_menos_0_1: TRUE 3/13, FALSE 1/5. Excepciones: TRUE sin el patrón: 10. FALSE sin el patrón: 4. Solidez baja: 18 videos y una sola fuente de carpetas.
- ocho_o_mas_cortes: TRUE 4/13, FALSE 3/5. Excepciones: TRUE sin el patrón: 9. FALSE sin el patrón: 2. Solidez baja: 18 videos y una sola fuente de carpetas.

El tramo quieto mediano es más alto en TRUE. El bucle es más frecuente en FALSE y también aparece en TRUE. Ninguna de las dos cosas queda demostrada como causa de una decisión de TikTok.

Videos con métricas de origen: 18.
