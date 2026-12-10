# Hipótesis Marco 2.1

Cada hipótesis está etiquetada. Sin causalidad automática.

## Señal `slideshow`

Etiqueta: **hipótesis experimental**. Confianza: media.

`slideshow` aparece en tasas similares (gap=0.0); poca separación en este n.

Limitaciones: Dataset pequeño, Etiquetas afirmadas por usuario, Proxy OpenCV posible si no hubo API

## Señal `congelamientos_prolongados`

Etiqueta: **hipótesis experimental**. Confianza: media.

`congelamientos_prolongados` aparece en tasas similares (gap=-0.0308); poca separación en este n.

Limitaciones: Dataset pequeño, Etiquetas afirmadas por usuario, Proxy OpenCV posible si no hubo API

## Señal `usa_fotografias`

Etiqueta: **hipótesis experimental**. Confianza: media.

`usa_fotografias` aparece en tasas similares (gap=-0.0308); poca separación en este n.

Limitaciones: Dataset pequeño, Etiquetas afirmadas por usuario, Proxy OpenCV posible si no hubo API

## Señal `fondo_estatico`

Etiqueta: **hipótesis experimental**. Confianza: media.

`fondo_estatico` aparece en tasas similares (gap=-0.0308); poca separación en este n.

Limitaciones: Dataset pequeño, Etiquetas afirmadas por usuario, Proxy OpenCV posible si no hubo API

## Señal `loops`

Etiqueta: **patrón observado**. Confianza: media.

La tasa de `loops` es mayor en penalizados afirmados (gap=0.3385). No implica causalidad ni regla oficial de TikTok MX.

Limitaciones: Dataset pequeño, Etiquetas afirmadas por usuario, Proxy OpenCV posible si no hubo API

## Brief Still Frame Content

Etiqueta: **regla oficial documentada**. Confianza: media.

El brief del usuario describe presentador/producto en imágenes fijas, fotos a pantalla completa y fondos que no cambian. Eso alimenta la etiqueta 'regla oficial documentada' solo como descripción del aviso recibido; umbrales numéricos del informe ausente quedan como hipótesis.

Limitaciones: Informe técnico de referencia no está en el árbol del proyecto

## Falso positivo candidato 87a922

Etiqueta: **hipótesis experimental**. Confianza: media.

El motor 2.0.0 marca riesgo técnico elevado (~46.95) con tramo quieto ~1.878 s en un video afirmado como aprobado. Útil para no forzar TRUE>FALSE y para separar lectura técnica (B) de similitud con penalizados (D).

Limitaciones: Un solo caso, Sin dictamen TikTok verificable en repo
