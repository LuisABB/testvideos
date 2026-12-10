# Comparación Marco 2.1 — penalizados disponibles vs aprobados

Comparación descriptiva. Sin causalidad automática. Etiquetas afirmadas por el usuario; no son dictamen TikTok.

n penalizados analizados: 5. n aprobados: 13.

## Tasas booleanas

| Característica | Tasa penalizados | n | Tasa aprobados | n |
|---|---:|---:|---:|---:|
| persona_se_mueve | None | 0 | None | 0 |
| producto_se_mueve | 1.0 | 5 | 1.0 | 13 |
| movimiento_real | 1.0 | 5 | 1.0 | 13 |
| fondo_estatico | 0.2 | 5 | 0.2308 | 13 |
| congelamientos_prolongados | 0.2 | 5 | 0.2308 | 13 |
| usa_fotografias | 0.2 | 5 | 0.2308 | 13 |
| slideshow | 0.0 | 5 | 0.0 | 13 |
| loops | 0.8 | 5 | 0.4615 | 13 |
| solo_movimiento_camara | None | 0 | None | 0 |
| interaccion_persona_producto | None | 0 | None | 0 |
| fotos_pantalla_completa | 0.0 | 5 | 0.0 | 13 |
| zoom_artificial | 0.0 | 5 | 0.0 | 13 |
| transiciones_simulan_movimiento | 0.0 | 5 | 0.0 | 13 |
| movimiento_artificial | 0.8 | 5 | 0.4615 | 13 |
| imagenes_repetidas | 0.8 | 5 | 0.4615 | 13 |

## Medias

| Métrica | Media penalizados | Media aprobados |
|---|---:|---:|
| duracion_dinamica_s | 12.6664 | 12.0166 |
| proporcion_dinamica | 0.8411 | 0.7975 |
| tramo_quieto_max_s | 0.3338 | 0.9567 |
| riesgo_tecnico | 37.042 | 22.0785 |

## Patrones

- Comunes penalizados: producto_se_mueve, movimiento_real, loops, movimiento_artificial, imagenes_repetidas
- Comunes aprobados: producto_se_mueve, movimiento_real
- Compartidas: movimiento_real, producto_se_mueve
- Solo penalizados: imagenes_repetidas, loops, movimiento_artificial
- Solo aprobados: —

## Caso 87a922 (FP candidato 2.0.0)

Archivo `87a92295413dc441eff85a33f4ef617f.mp4`. Riesgo técnico: 46.95.
Tramo quieto: 1.878 s.

| Señal | Caso | Tasa penalizados |
|---|---|---:|
| slideshow | False | 0.0 |
| congelamientos_prolongados | True | 0.2 |
| loops | False | 0.8 |
| fondo_estatico | True | 0.2 |
| usa_fotografias | True | 0.2 |

## FP/FN (etiqueta afirmada)

{"definicion_positiva": "slideshow|congelados|fotos_pantalla_completa|(quieto>=1.2 y fondo_estatico)", "tp": 1, "fn": 4, "fp": 3, "tn": 10, "nota": "Respecto a etiqueta afirmada del usuario, no a un ground truth oficial de TikTok."}
