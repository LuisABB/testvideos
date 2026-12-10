# Predictor experimental de Still Frame Content

Este resultado no sustituye al detector 2.0.0 y no es una probabilidad de sanción.
La clase positiva es la infracción confirmada. La aceptación confirmada es la clase negativa.
Un video sin aviso conocido permanece desconocido y no entra en las tasas.

Videos en disco: 18. El encargo menciona 19; no hay un decimonoveno archivo.
Infracciones confirmadas: 1. Aceptados sin infracción observada: 1. Desconocidos: 16.

La captura con tres registros de infracción no está entre los archivos del proyecto. Solo se confirma el video cuyo informe guardado coincide con la sanción descrita por el usuario. Los otros avisos no se asignan a un archivo. La carpeta FALSE no confirma una infracción y la carpeta TRUE no confirma una aceptación.

## Validación cruzada, un video fuera

Cada regla se elige solo con el resto de videos etiquetados. Con una sola infracción y una sola aceptación, el entrenamiento de cada partición tiene una clase. La regla se abstiene.

Predichos: 0. Abstenciones: 2.
Sensibilidad: no estimable. Intervalo 95 %: no estimable.
Especificidad: no estimable. Intervalo 95 %: no estimable.
Precisión: no estimable. Intervalo 95 %: no estimable.
Matriz: {"infraccion_confirmada_alerta": 0, "infraccion_confirmada_sin_alerta": 0, "aceptado_alerta": 0, "aceptado_sin_alerta": 0}.

No hay falsos positivos ni falsos negativos del predictor experimental: no emitió alertas.

## Referencia del detector 2.0.0

La alerta visual ya guardada no se reajustó con estas etiquetas. Sirve de comparación y no es el predictor experimental.

Sensibilidad: 1.0 (intervalo 95 % [0.2065, 1.0]). Especificidad: 0.0 (intervalo 95 % [0.0, 0.7935]). Precisión: 0.5 (intervalo 95 % [0.0945, 0.9055]).
Matriz: {"infraccion_confirmada_alerta": 1, "infraccion_confirmada_sin_alerta": 0, "aceptado_alerta": 1, "aceptado_sin_alerta": 0}.

### Errores de esa referencia y su evidencia temporal

- falso_positivo: `87a92295413dc441eff85a33f4ef617f.mp4`. Tramo quieto 1.878 s. Segmentos estáticos: static 10.64-10.85; frozen 10.85-11.89; frozen 12.52-14.40; static 14.40-14.61. Bucle: No disponible. Cortes: 4.38-4.59; 5.22-5.43; 8.56-8.77; 11.89-12.31.

## Señales observadas

Una diferencia entre dos videos no muestra que la señal cause la infracción.
- tramo_quieto_max_s: infracción confirmada 1.669–1.669 (n=1); aceptación confirmada 1.878–1.878 (n=1); desconocidos 0.0–2.087 (n=16).
- proporcion_baja_variacion: infracción confirmada 0.139–0.139 (n=1); aceptación confirmada 0.252–0.252 (n=1); desconocidos 0.0–0.139 (n=16).
- proporcion_fotogramas_repetidos: infracción confirmada 0.131–0.131 (n=1); aceptación confirmada 0.209–0.209 (n=1); desconocidos 0.0–0.167 (n=16).
- bucle: infracción confirmada 0.0–0.0 (n=1); aceptación confirmada 0.0–0.0 (n=1); desconocidos 0.0–1.0 (n=16).
- transiciones: infracción confirmada 8.0–8.0 (n=1); aceptación confirmada 4.0–4.0 (n=1); desconocidos 2.0–10.0 (n=16).
- cortes_s: infracción confirmada 2.337–2.337 (n=1); aceptación confirmada 1.043–1.043 (n=1); desconocidos 0.417–2.546 (n=16).
- segmentos_congelados: infracción confirmada 1.0–1.0 (n=1); aceptación confirmada 2.0–2.0 (n=1); desconocidos 0.0–2.0 (n=16).
- segmentos_casi_estaticos: infracción confirmada 2.0–2.0 (n=1); aceptación confirmada 2.0–2.0 (n=1); desconocidos 0.0–2.0 (n=16).
- negro_s: infracción confirmada 0.0–0.0 (n=1); aceptación confirmada 0.459–0.459 (n=1); desconocidos 0.0–0.668 (n=16).
- zoom_s: infracción confirmada 0.0–0.0 (n=1); aceptación confirmada 0.0–0.0 (n=1); desconocidos 0.0–0.0 (n=16).
- cambios_centro: infracción confirmada 1.0–1.0 (n=1); aceptación confirmada 0.0–0.0 (n=1); desconocidos 0.0–0.0 (n=16).

## Qué falta para una validación externa

Hacen falta avisos de TikTok asociados a cada archivo, con fecha y motivo, de videos que no se usaron para elegir esta lectura.
También hacen falta aceptaciones confirmadas, no solo la ausencia de un aviso.
Con un caso confirmado de cada clase, la evaluación no es estable: cualquier video nuevo puede cambiarla por completo.
