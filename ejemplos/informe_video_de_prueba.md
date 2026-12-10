# Informe de ejemplo

Este informe se generó el 22 de octubre de 2026 ejecutando Marco sobre
`ejemplos/video_de_prueba_presentacion.mp4`.

Ese archivo es un video vertical renderizado en este equipo: cuatro fotos de un
reloj dibujado, fundidos cortos y una pantalla final con un rectángulo. No es
un export de Seedance 2.0 Fast ni un video de la cuenta. Las cifras de abajo
salen de esa medición, no de un texto de muestra.

# Informe ejemplo

Archivo: video_de_prueba_presentacion.mp4

> Este informe estima riesgos con los controles que sí se ejecutaron. No es una aprobación de TikTok y no certifica que el video cumpla las normas.

**Categoría:** RIESGO ALTO
**Riesgo estimado:** 51.32 / 100
**Confianza del detector visual:** 1.0

riesgo_global = suma(peso_normalizado × riesgo_del_módulo). Los pesos se renormalizan entre los módulos que sí devolvieron puntuación. Pesos base: visual 0.5, comercial 0.15, producto 0.15, IA 0.1, audio 0.1. Esta cifra es un riesgo estimado, no la confianza del detector.

## 1. Resumen

Hay 9 hallazgos para revisar antes de publicar. El primero es «Fotograma congelado o fotografía sostenida» de 0.0 s a 1.8 s. El tramo de baja variación más largo mide 3.0 s. Corrige y vuelve a analizar. Este informe no aprueba el video.

## 2. Riesgo visual

Estado: ok. Medición local de fotogramas con OpenCV.
Riesgo del módulo: 71.25
Fórmula: riesgo_visual = min(100, min(duración_máxima/4.0, 1)×35.0 + min((segundos_baja_variación/duración)/0.45, 1)×25.0 + 20.0 si hay presentación de fotografías + min(segundos_zoom/3.0, 1)×10.0 + min(segundos_negro/2.0, 1)×5.0 + 5.0 si hay bucle). Solo entran tramos de baja variación de al menos 0.8 s. RIESGO ALTO si hay presentación, o la duración máxima ≥ 3.0 s, o la puntuación ≥ 55.

### Fotograma congelado o fotografía sostenida (0.00–1.80 s)

Entre 0.00 s y 1.80 s la MAD media es 0.0000 (umbral estático 0.05). El flujo medio es 0.00 px/s y el de la zona con más movimiento es 0.00 px/s (umbral de zona 6.5). La fracción de píxeles que cambian es 0.000.

Métrica mad = 0.0. Congelado si MAD ≤ umbral_congelado, el flujo máximo entre 16 zonas ≤ umbral_flujo_congelado y la fracción de píxeles con diferencia > 12 niveles ≤ 0.012. Casi estático usa los umbrales estáticos y fracción ≤ 0.025. MAD = mean(|gris_i − gris_anterior|) / 255, sobre el fotograma reducido.
Confianza del detector en este hallazgo: 1.0. 0.5 × (1 − MAD / umbral_MAD_estático) + 0.5 × (1 − flujo / umbral_flujo_estático), recortado a [0, 1].
Recomendación: Este tramo no tiene movimiento medible. Regraba el segundo con la muñeca girando el reloj o con un travelling corto. No basta con alargar una foto.

### Fotograma congelado o fotografía sostenida (2.20–4.00 s)

Entre 2.20 s y 4.00 s la MAD media es 0.0000 (umbral estático 0.05). El flujo medio es 0.00 px/s y el de la zona con más movimiento es 0.00 px/s (umbral de zona 6.5). La fracción de píxeles que cambian es 0.000.

Métrica mad = 0.0. Congelado si MAD ≤ umbral_congelado, el flujo máximo entre 16 zonas ≤ umbral_flujo_congelado y la fracción de píxeles con diferencia > 12 niveles ≤ 0.012. Casi estático usa los umbrales estáticos y fracción ≤ 0.025. MAD = mean(|gris_i − gris_anterior|) / 255, sobre el fotograma reducido.
Confianza del detector en este hallazgo: 1.0. 0.5 × (1 − MAD / umbral_MAD_estático) + 0.5 × (1 − flujo / umbral_flujo_estático), recortado a [0, 1].
Recomendación: Este tramo no tiene movimiento medible. Regraba el segundo con la muñeca girando el reloj o con un travelling corto. No basta con alargar una foto.

### Fotograma congelado o fotografía sostenida (4.40–6.20 s)

Entre 4.40 s y 6.20 s la MAD media es 0.0000 (umbral estático 0.05). El flujo medio es 0.00 px/s y el de la zona con más movimiento es 0.00 px/s (umbral de zona 6.5). La fracción de píxeles que cambian es 0.000.

Métrica mad = 0.0. Congelado si MAD ≤ umbral_congelado, el flujo máximo entre 16 zonas ≤ umbral_flujo_congelado y la fracción de píxeles con diferencia > 12 niveles ≤ 0.012. Casi estático usa los umbrales estáticos y fracción ≤ 0.025. MAD = mean(|gris_i − gris_anterior|) / 255, sobre el fotograma reducido.
Confianza del detector en este hallazgo: 1.0. 0.5 × (1 − MAD / umbral_MAD_estático) + 0.5 × (1 − flujo / umbral_flujo_estático), recortado a [0, 1].
Recomendación: Este tramo no tiene movimiento medible. Regraba el segundo con la muñeca girando el reloj o con un travelling corto. No basta con alargar una foto.

### Fotograma congelado o fotografía sostenida (6.60–8.40 s)

Entre 6.60 s y 8.40 s la MAD media es 0.0000 (umbral estático 0.05). El flujo medio es 0.00 px/s y el de la zona con más movimiento es 0.00 px/s (umbral de zona 6.5). La fracción de píxeles que cambian es 0.000.

Métrica mad = 0.0. Congelado si MAD ≤ umbral_congelado, el flujo máximo entre 16 zonas ≤ umbral_flujo_congelado y la fracción de píxeles con diferencia > 12 niveles ≤ 0.012. Casi estático usa los umbrales estáticos y fracción ≤ 0.025. MAD = mean(|gris_i − gris_anterior|) / 255, sobre el fotograma reducido.
Confianza del detector en este hallazgo: 1.0. 0.5 × (1 − MAD / umbral_MAD_estático) + 0.5 × (1 − flujo / umbral_flujo_estático), recortado a [0, 1].
Recomendación: Este tramo no tiene movimiento medible. Regraba el segundo con la muñeca girando el reloj o con un travelling corto. No basta con alargar una foto.

### Posible pantalla final estática (8.60–11.60 s)

Entre 8.60 s y 11.60 s la MAD media es 0.0000 (umbral estático 0.05). El flujo medio es 0.00 px/s y el de la zona con más movimiento es 0.00 px/s (umbral de zona 6.5). La fracción de píxeles que cambian es 0.000.

Métrica mad = 0.0. Congelado si MAD ≤ umbral_congelado, el flujo máximo entre 16 zonas ≤ umbral_flujo_congelado y la fracción de píxeles con diferencia > 12 niveles ≤ 0.012. Casi estático usa los umbrales estáticos y fracción ≤ 0.025. MAD = mean(|gris_i − gris_anterior|) / 255, sobre el fotograma reducido.
Confianza del detector en este hallazgo: 1.0. 0.5 × (1 − MAD / umbral_MAD_estático) + 0.5 × (1 − flujo / umbral_flujo_estático), recortado a [0, 1].
Recomendación: La pantalla final queda fija. Acórtala por debajo de un segundo o ciérrala con el reloj en la muñeca, no con un logotipo quieto.

### Presentación de imágenes con cambios de plano (0.00–11.60 s)

Hay al menos 3 tramos de baja variación de 0.8 s o más, separados por cortes. Un cambio de escena no cuenta como movimiento dentro del plano.

Métrica slideshow_holds = 5.0. Patrón si los tramos congelados, estáticos o de zoom de ≥ 0.8 s son ≥ 3.
Confianza del detector en este hallazgo: 0.8. La confianza de este patrón es fija en 0.80 cuando se cumple el conteo de tramos; no es una probabilidad de sanción.
Recomendación: No publiques una sucesión de fotos del reloj, aunque haya fundidos. Graba planos continuos en los que el producto y la cámara se muevan.

## 3. Riesgo de contenido comercial

Estado: ok. Texto leído en local con Tesseract.
Riesgo del módulo: 20.0
Fórmula: 20 puntos por cada tipo de afirmación a verificar (agua, material, garantía, absoluta, precio, marca), con tope 100. El número no dice que la frase sea falsa.

### Afirmación a verificar: Garantía (2.20–4.00 s)

Aparece «garantia, garantía». Hay que contrastarlo con la ficha real del reloj. No se clasifica como falso. Ejemplo: Garantia de por

Métrica tipos_de_afirmacion = 1. 20 puntos por cada tipo de afirmación a verificar (agua, material, garantía, absoluta, precio, marca), con tope 100. El número no dice que la frase sea falsa.
Confianza del detector en este hallazgo: 0.7. 0.70 fijo: el texto coincidió con el léxico. No es la probabilidad de que la afirmación sea falsa.
Recomendación: Contrasta la frase con la ficha, la garantía y las fotos reales. Si no puedes respaldarla, quítala del video.

## 4. Riesgo de fidelidad del producto

Estado: skipped. No hay fotos del reloj. La fidelidad respecto a tu producto no se comprobó.
Riesgo del módulo: no calculado
Fórmula: Sin fotos de referencia no hay puntuación de fidelidad.

Sin hallazgos en este módulo.

## 5. Riesgo relacionado con contenido generado por IA

Estado: ok. Análisis local de la secuencia. No hay proveedor multimodal. El análisis de secuencia usa solo las métricas locales.
Riesgo del módulo: 50.0
Fórmula: 25 puntos por cada indicio visual, tope 100. No estima la probabilidad de que el video sea de IA.

### Indicio visual, no una prueba de origen (0.00–11.60 s)

La estructura es de presentación de imágenes, no de un plano continuo. La apariencia no permite afirmar que el video sea generado.

Métrica indicadores = 2. 25 puntos por indicador (presentación, zoom, salto de diseño, plano fijo ≥ 3 s), tope 100. La categoría de este módulo no pasa de REVISAR.
Confianza del detector en este hallazgo: 0.5. 0.50 fijo: es un indicio a partir de métricas, no una clasificación de origen.
Recomendación: Revisa el plano. Si usaste Seedance u otra herramienta, comprueba el etiquetado en la publicación; esta lista no lo da por hecho.

### Indicio visual, no una prueba de origen (0.00–11.60 s)

Hay una fotografía o un fotograma fijo de 3 s o más. La apariencia no permite afirmar que el video sea generado.

Métrica indicadores = 2. 25 puntos por indicador (presentación, zoom, salto de diseño, plano fijo ≥ 3 s), tope 100. La categoría de este módulo no pasa de REVISAR.
Confianza del detector en este hallazgo: 0.5. 0.50 fijo: es un indicio a partir de métricas, no una clasificación de origen.
Recomendación: Revisa el plano. Si usaste Seedance u otra herramienta, comprueba el etiquetado en la publicación; esta lista no lo da por hecho.

## 6. Riesgo de audio y texto en pantalla

Estado: ok. Sin pista de audio.
Riesgo del módulo: 0.0
Fórmula: El audio no suma riesgo por sí solo. Un video sin voz queda en información, no en riesgo alto.

### El archivo no trae pista de audio (0.00–11.60 s)

ffprobe no encontró una pista de audio. Eso no es lo mismo que un plano sin movimiento, y no se toma como infracción automática. La Content Policy de México, en la consulta del 22 de octubre de 2026, sí menciona la falta de interacción verbal como contenido de baja calidad: hay que revisarlo a mano.

Métrica audio_streams = 0. Número de pistas de audio que reporta ffprobe.
Confianza del detector en este hallazgo: 0.99. La confianza es alta porque ffprobe no vio ninguna pista, no porque se juzgue la política.
Recomendación: Si el video debe demostrar el reloj en voz alta, graba una narración. Si va a ir mudo a propósito, comprueba la política vigente antes de publicar.

## 7. Línea de tiempo

- 0.00–1.80 s · revisar · Fotograma congelado o fotografía sostenida
- 0.00–11.60 s · revisar · Indicio visual, no una prueba de origen
- 0.00–11.60 s · revisar · Indicio visual, no una prueba de origen
- 0.00–11.60 s · info · El archivo no trae pista de audio
- 0.00–11.60 s · alto · Presentación de imágenes con cambios de plano
- 2.20–4.00 s · revisar · Afirmación a verificar: Garantía
- 2.20–4.00 s · revisar · Fotograma congelado o fotografía sostenida
- 4.40–6.20 s · revisar · Fotograma congelado o fotografía sostenida
- 6.60–8.40 s · revisar · Fotograma congelado o fotografía sostenida
- 8.60–11.60 s · alto · Posible pantalla final estática

## 10. Lista de verificación

- [pendiente] Revisar cada tramo quieto de más de un segundo y sustituirlo por movimiento de muñeca, reloj o cámara.
- [pendiente] Confirmar que los cambios de plano no se estén usando como si fueran movimiento real.
- [pendiente] Verificar precios, garantía, materiales y resistencia al agua con la ficha del producto.
- [no_ejecutado] Comparar caja, esfera, agujas, correa y logotipo con las fotos reales.
- [manual] Comprobar en la publicación el etiquetado de contenido generado o editado de forma significativa. Una palabra en pantalla no cierra este punto.
- [manual] Volver a abrir la Content Policy de TikTok Shop México el día de la publicación.
- [manual] Escuchar el audio y decidir si hace falta narración. La ausencia de voz no se marca sola como infracción.
- [manual] Subir la versión corregida y comparar el informe. No se modifica el archivo original.

## Limitaciones

- El muestreo visual usa unos 5.0 fotogramas por segundo, no todos los del archivo.
- La confianza del detector y el riesgo estimado son cifras distintas.
- Análisis local de la secuencia. No hay proveedor multimodal. El análisis de secuencia usa solo las métricas locales.
- No hay motor de transcripción. Define WHISPER_PROVIDER=faster_whisper (local) u openai.
- No hay un identificador de música configurado. Hace falta una base de huellas de audio con licencia. No se informa ninguna pista.
- Las fichas de política tienen fecha de consulta. Hay que releerlas antes de publicar.
- La similitud de color no demuestra que el producto sea el de la foto.
- No se modifica el archivo original.
