# Recomendaciones para el detector

No se cambia la configuración de producción. La regla sombra anterior no superó al detector 2.0.0 al dejar cada video fuera.

## Prioridad 1. Guardar el campo que originó la carpeta

Evidencia: la etiqueta actual es el directorio. El MP4 solo muestra `vid:` y `aigc_label_type` igual en los 18 archivos.
Prueba: volver a exportar un lote con el nombre del estado de TikTok en un sidecar que no altere el video, y comprobar que la carpeta coincide con ese campo.

## Prioridad 2. Separar bucle y tramo quieto en la comparación

Evidencia: en este lote el bucle aparece en 4 de 5 carpetas FALSE y también en parte de TRUE. El tramo quieto largo es más propio de TRUE.
Prueba: en sombra, contar las dos alertas por separado sobre un lote nuevo. No ajustar el umbral con estos 18 videos.

## Prioridad 3. Intervalo del bucle cuando no llega a hallazgo

Evidencia: algunos archivos tienen bucle en la métrica y el intervalo queda sin guardar si no supera la duración mínima.
Prueba: añadir el periodo al informe sin cambiar la categoría. Comparar con la versión 2.0.0.

Hasta que esa comparación exista, no se afirma que el detector haya mejorado.

Patrones revisados: tramo_quieto_al_menos_1_2s, bucle_medido, cambio_de_centro, error_de_texto, pantalla_negra, zoom, presentacion, fotogramas_repetidos_al_menos_0_1, ocho_o_mas_cortes.
