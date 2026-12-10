# Auditoría de discrepancias visuales — Marco 2.1.0-exp

Detector producción: 2.0.0. Experimental: 2.1.0-exp.

**Sin nuevas llamadas a OpenAI/Claude.** Solo respuestas y frames ya guardados.

## Causa raíz (falsos negativos y discrepancias)

1. **OpenAI niega flags still-frame** (`slideshow=false`, `usa_fotografias=false`) incluso cuando su propia narrativa habla de planos de producto, cortes y montajes; Claude marca `slideshow/usa_fotografias=true` en la mayoría.
2. **Falsos negativos de “segmentos problemáticos”**: el contador de Fase 2 exige `caracteristica` ∈ {usa_fotografias, slideshow, …} o la palabra “foto/estatic” en descripción. OpenAI pone etiquetas libres (`Acercamiento`, `Corte y giro…`) → **0 matches** pese a tener 7–10 hallazgos.
3. **Prompt/schema insuficientes**: un solo booleano `slideshow` mezcla fotografía fija, diapositivas, freeze y plano quieto. Los modelos lo interpretan distinto.
4. **Sesgo de OpenAI hacia “movimiento real”**: interpreta zoom/corte/cambio de encuadre como dinámica; Claude etiqueta catálogo estático.
5. **Muestreo no es la causa principal**: ~2 FPS + densificación, hasta 12 ventanas / ~72 JPEG sobre ~15 s, orden cronológico conservado. Representa bien la línea temporal; el desacuerdo es interpretativo.
6. **Parser actual**: en esta corrida `repair_mode=full` y `parse_error` ausente para estos 5+TRUE; no se pierden JSON enteros. El problema no es parse vacío como en la corrida anterior.

## Muestreo (ejemplo 7684497442854718740)

- Frames en índice: 87
- Duración: 15.067 s · base_fps=2.0
- Secuencias totales: 16 · ventanas enviadas ≤12 · frames enviados ≈72
- Orden cronológico: True · gap mediano=0.109 · gap max=0.5
- 72 JPEG en hasta 12 ventanas sobre 15.067 s; índice local tiene 87 marcas (~2 FPS + densificación).

Las ventanas 13+ del índice **no** se envían (tope 12). En videos densos (~87 marcas) se omiten ~15 JPEG del final relativo al índice, pero los ~15 s siguen cubiertos por el muestreo 2 FPS en las primeras ventanas.

## Videos penalizados (afirmados por usuario)

### `7696010953292303637`

- Grupo meta: penalizado_afirmado
- Moderación registrada: penalizado_afirmado_por_usuario (procedencia: indicado por el usuario; evidencia: afirmado_por_usuario)
- Producto/aviso: CURREN 8445 — Presentador y producto en imágenes fijas sobre fondo que no cambia

#### OpenAI

- Presentación: Primeros planos de varias versiones del reloj, sobre soportes y en una muñeca; al final aparecen alineados.
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": true, "producto_se_mueve": true, "interaccion_persona_producto": true, "solo_movimiento_camara": false, "fondo_estatico": false, "fondo_cambia": true, "usa_fotografias": false, "slideshow": false, "imagenes_repetidas": false, "loops": false, "congelamientos_prolongados": false, "fotos_pantalla_completa": false, "zoom_artificial": false, "transiciones_simulan_movimiento": false, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: —
- Fenómenos (heurística sobre respuesta): `{"fotografia_fija_o_insertada": false, "presentacion_varias_fotos_o_diapositivas": false, "congelamiento_fotograma_video": false, "plano_real_poco_movimiento": true, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": true, "movimiento_reloj": true, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=5068

JSON extracto:

```json
{
  "presentacion_reloj": "Primeros planos de varias versiones del reloj, sobre soportes y en una muñeca; al final aparecen alineados.",
  "slideshow": false,
  "usa_fotografias": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_real": true,
  "segmentos_fotografia_count": null,
  "confianza_global": 0.84
}
```

Texto original (excerpt):

```
{
  "presentacion_reloj": "Primeros planos de varias versiones del reloj, sobre soportes y en una muñeca; al final aparecen alineados.",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_humano_nivel": "medio",
  "movimiento_producto_nivel": "medio",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": true,
  "fondo_estatico": false,
  "fondo_cambia": true,
  "tipo_transiciones": "mixta",
  "usa_fotografias": false,
  "slideshow": false,
  "imagenes_repetidas": false,
  "loops": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "zoom_artificial": false,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": null,
  "duracion_estaticos_total_s": null,
  "tramo_quieto_max_s": null,
  "duracion_dinamica_s": null,
  "proporcion_dinamica": null,
  "caracteristicas_recurrentes": [
    "Primeros planos de esferas y brazaletes metálicos entre 0.000 y 10.000 s.",
    "Fondos oscuros y reflejos de estudio entre 0.000 y 15.017 s.",
    "Variantes de color del reloj entre 3.756 y 14.500 s."
  
```

Hallazgos:

- 0.0–1.357 s · **Acercamiento**: Reloj azul y de tono oro rosado apoyado sobre superficies oscuras; aumenta su tamaño en el encuadre.
- 1.357–3.652 s · **Corte y movimiento humano**: Cambio de plano a una muñeca con el reloj azul; la muñeca gira y deja ver la esfera.
- 3.652–5.634 s · **Corte y giro aparente del producto**: Cambio a un reloj negro sobre un soporte; su ángulo cambia gradualmente.
- 5.634–7.0 s · **Corte e interacción persona-producto**: Cambio a un reloj plateado de esfera azul en una muñeca, con variaciones leves de posición.
- 7.0–8.5 s · **Corte y acercamiento**: Cambio a un reloj plateado y dorado de esfera blanca sobre un soporte oscuro; aumenta ligeramente de tamaño.
- 8.5–10.5 s · **Cambios de plano**: Aparece una variante bicolor de esfera negra sobre un entorno oscuro con accesorios; después cambia a una fila de relojes.
- 10.5–15.017 s · **Alejamiento y efecto gráfico**: Una fila de cinco relojes se encuadra progresivamente más lejos; aparece el logotipo CURREN y la imagen se oscurece al final.

#### Claude

- Presentación: Secuencia mixta: primero reloj sobre piedras (0-1.4s), luego en muñeca humana (1.5-7.1s), después sobre pedestales giratorios (3.8-10s), y finalmente grupo de 5 relojes con logo de marca (10.5-15s)
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": true, "producto_se_mueve": true, "interaccion_persona_producto": true, "solo_movimiento_camara": false, "fondo_estatico": false, "fondo_cambia": true, "usa_fotografias": false, "slideshow": false, "imagenes_repetidas": true, "loops": true, "congelamientos_prolongados": false, "fotos_pantalla_completa": false, "zoom_artificial": false, "transiciones_simulan_movimiento": false, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: —
- Fenómenos: `{"fotografia_fija_o_insertada": false, "presentacion_varias_fotos_o_diapositivas": false, "congelamiento_fotograma_video": false, "plano_real_poco_movimiento": false, "movimiento_camara": false, "movimiento_fondo": true, "movimiento_persona": true, "movimiento_reloj": true, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=6157

```json
{
  "presentacion_reloj": "Secuencia mixta: primero reloj sobre piedras (0-1.4s), luego en muñeca humana (1.5-7.1s), después sobre pedestales giratorios (3.8-10s), y finalmente grupo de 5 relojes con logo de marca (10.5-15s)",
  "slideshow": false,
  "usa_fotografias": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_real": true,
  "segmentos_fotografia_count": 0,
  "confianza_global": 0.92
}
```

```
```json
{
  "presentacion_reloj": "Secuencia mixta: primero reloj sobre piedras (0-1.4s), luego en muñeca humana (1.5-7.1s), después sobre pedestales giratorios (3.8-10s), y finalmente grupo de 5 relojes con logo de marca (10.5-15s)",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_humano_nivel": "bajo",
  "movimiento_producto_nivel": "medio",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": true,
  "fondo_estatico": false,
  "fondo_cambia": true,
  "tipo_transiciones": "cortes",
  "usa_fotografias": false,
  "slideshow": false,
  "imagenes_repetidas": true,
  "loops": true,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "zoom_artificial": false,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": 0,
  "duracion_estaticos_total_s": 0,
  "tramo_quieto_max_s": 0,
  "duracion_dinamica_s": 15.017,
  "proporcion_dinamica": 1.0,
  "caracteristicas_recurrentes": [
    "Reloj marca CURREN con esfera azul y detalles dorados/rosados",
    "Mismo modelo de reloj en diferentes colores (azu
```

Hallazgos:

- 0.0–1.357 s · **producto_estatico_sobre_superficie**: Reloj azul con caja oro rosa sobre piedras apiladas negras, fondo con tela azul difuminada
- 1.461–3.0 s · **interaccion_humana_real**: Reloj azul en muñeca humana, brazo con camisa blanca y saco oscuro, movimiento sutil de rotación de muñeca
- 3.348–3.756 s · **corte_edicion**: Transición abrupta: de muñeca con reloj azul a pedestal con reloj negro
- 3.756–5.634 s · **rotacion_producto_pedestal**: Reloj negro sobre pedestal circular negro girando lentamente, fondo azul difuminado
- 5.739–7.095 s · **interaccion_humana_dinamica**: Reloj plateado en muñeca, movimiento de brazo con objeto borroso (posiblemente pluma) en fondo
- 6.886–7.095 s · **loop_detectado**: Secuencia repetida: mismos fotogramas de muñeca con reloj plateado que aparecen en 5.739-6.043s
- 7.095–9.0 s · **rotacion_producto_pedestal**: Reloj dorado/plateado bicolor sobre pedestal negro girando, fondo oscuro con luces bokeh
- 9.0–10.5 s · **producto_estatico_composicion**: Reloj dorado/negro sobre superficie texturizada (cuero), objetos decorativos (balas) en fondo
- 10.5–15.017 s · **composicion_catalogo_con_graficos**: Cinco relojes alineados sobre superficie reflectante negra, logo CURREN aparece en 13s, relojes se desvanecen gradualmente

#### Diferencias booleanas

- `imagenes_repetidas`: OpenAI=False · Claude=True
- `loops`: OpenAI=False · Claude=True

#### Evidencia visual (JPEG locales)

- t=0.0s · openai_Acercamiento · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t00.000_openai_Acercamiento.jpg`
- t=1.357s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t01.357_openai_fin.jpg`
- t=3.652s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t03.652_openai_fin.jpg`
- t=5.634s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t05.634_openai_fin.jpg`
- t=7.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t07.000_openai_fin.jpg`
- t=8.5s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t08.500_openai_fin.jpg`
- t=10.5s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t10.500_openai_fin.jpg`
- t=15.017s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t15.017_openai_fin.jpg`
- t=1.461s · claude_interaccion_humana_real · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t01.461_claude_interaccion_humana_real.jpg`
- t=3.0s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t03.000_claude_fin.jpg`
- t=3.348s · claude_corte_edicion · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t03.348_claude_corte_edicion.jpg`
- t=3.756s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t03.756_claude_fin.jpg`
- t=5.739s · claude_interaccion_humana_dinamica · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t05.739_claude_interaccion_humana_dinamica.jpg`
- t=7.095s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7696010953292303637/t07.095_claude_fin.jpg`

**Conclusión técnica:** OpenAI reportó 7 hallazgos narrativos pero 0 'segmentos problemáticos' porque caracteristica no usa el vocabulario del filtro (usa_fotografias/slideshow/...).

Limitaciones: No se rellamó a los modelos; solo respuestas guardadas.; La etiqueta TRUE/FALSE es afirmación de usuario, no dictamen TikTok verificable en repo.; Las capturas son el JPEG más cercano al timestamp declarado por el modelo.; OpenAI usa etiquetas libres en hallazgos.caracteristica; el filtro Fase2 de 'problemáticos' no las reconoce.

### `7694527491192540436`

- Grupo meta: penalizado_afirmado
- Moderación registrada: penalizado_afirmado_por_usuario (procedencia: indicado por el usuario; evidencia: afirmado_por_usuario)
- Producto/aviso: CURREN 9079 — Presentador y producto en imágenes fijas sobre fondo que no cambia

#### OpenAI

- Presentación: Relojes en muñeca, alineados y en primeros planos; variantes de varios colores (0.0–15.0 s).
- Bools: `{"persona_real": null, "producto_fisico": null, "persona_se_mueve": true, "producto_se_mueve": true, "interaccion_persona_producto": true, "solo_movimiento_camara": false, "fondo_estatico": false, "fondo_cambia": true, "usa_fotografias": false, "slideshow": false, "imagenes_repetidas": false, "loops": false, "congelamientos_prolongados": false, "fotos_pantalla_completa": false, "zoom_artificial": false, "transiciones_simulan_movimiento": false, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: persona_real, producto_fisico
- Fenómenos (heurística sobre respuesta): `{"fotografia_fija_o_insertada": false, "presentacion_varias_fotos_o_diapositivas": false, "congelamiento_fotograma_video": false, "plano_real_poco_movimiento": true, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": true, "movimiento_reloj": true, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=5241

JSON extracto:

```json
{
  "presentacion_reloj": "Relojes en muñeca, alineados y en primeros planos; variantes de varios colores (0.0–15.0 s).",
  "slideshow": false,
  "usa_fotografias": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_real": true,
  "segmentos_fotografia_count": null,
  "confianza_global": 0.75
}
```

Texto original (excerpt):

```
{
  "presentacion_reloj": "Relojes en muñeca, alineados y en primeros planos; variantes de varios colores (0.0–15.0 s).",
  "persona_real": null,
  "producto_fisico": null,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_humano_nivel": "bajo",
  "movimiento_producto_nivel": "bajo",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": true,
  "fondo_estatico": false,
  "fondo_cambia": true,
  "tipo_transiciones": "mixta",
  "usa_fotografias": false,
  "slideshow": false,
  "imagenes_repetidas": false,
  "loops": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "zoom_artificial": false,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": null,
  "duracion_estaticos_total_s": null,
  "tramo_quieto_max_s": null,
  "duracion_dinamica_s": null,
  "proporcion_dinamica": null,
  "caracteristicas_recurrentes": [
    "Esferas redondas con números romanos y caja dorada (1.7–15.0 s).",
    "Fondos cálidos, flores y superficies con aspecto de mármol (1.7–15.0 s).",
    "Variantes de correa y esfera en distintos colores (1.7–3.8 s y 12.4–15
```

Hallazgos:

- 0.0–1.6 s · **Presentación en muñeca y movimiento leve**: Una mujer aparece con un reloj claro en la muñeca apoyada cerca del hombro.
- 1.6–3.9 s · **Corte y desplazamiento del encuadre**: Corte a una fila de relojes de colores sobre una superficie reflectante.
- 3.9–5.1 s · **Detalle de producto y cambio de encuadre**: Primerísimo plano de una esfera verde con el texto CURREN BLANCHE.
- 5.2–10.0 s · **Montaje de planos de producto**: Se suceden vistas de relojes verdes, marrones, azules y blancos, de pie o apoyados.
- 10.1–10.9 s · **Uso del reloj y movimiento humano leve**: Manos junto a flores; un reloj claro está sujeto a la muñeca.
- 11.0–12.4 s · **Fundido y composición gráfica**: Detalle de una esfera clara que se superpone gradualmente con una fila de relojes y texto.
- 12.4–15.0 s · **Cierre gráfico y fundido de texto**: Fila de seis relojes con el texto CURREN BLANCHE y «TU ESTILO NUESTRA PASIÓN»; el texto desaparece al final.

#### Claude

- Presentación: Secuencia mixta: modelo en pose estática con reloj en muñeca (0-1.6s), colección de relojes en fila sobre superficie (1.7-3.5s), primeros planos de relojes individuales (3.9-11s), cierre con colección completa y texto promocional (12-15s)
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": false, "producto_se_mueve": false, "interaccion_persona_producto": null, "solo_movimiento_camara": true, "fondo_estatico": true, "fondo_cambia": true, "usa_fotografias": true, "slideshow": true, "imagenes_repetidas": false, "loops": true, "congelamientos_prolongados": true, "fotos_pantalla_completa": true, "zoom_artificial": true, "transiciones_simulan_movimiento": false, "movimiento_real": false, "movimiento_artificial": true}`
- Null/ausentes: interaccion_persona_producto
- Fenómenos: `{"fotografia_fija_o_insertada": true, "presentacion_varias_fotos_o_diapositivas": true, "congelamiento_fotograma_video": true, "plano_real_poco_movimiento": false, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": false, "movimiento_reloj": false, "interaccion_persona_reloj": false}`
- repair_mode=full parse_error=None raw_text_len=7199

```json
{
  "presentacion_reloj": "Secuencia mixta: modelo en pose estática con reloj en muñeca (0-1.6s), colección de relojes en fila sobre superficie (1.7-3.5s), primeros planos de relojes individuales (3.9-11s), cierre con colección completa y texto promocional (12-15s)",
  "slideshow": true,
  "usa_fotografias": true,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_real": false,
  "segmentos_fotografia_count": 5,
  "confianza_global": 0.95
}
```

```
```json
{
  "presentacion_reloj": "Secuencia mixta: modelo en pose estática con reloj en muñeca (0-1.6s), colección de relojes en fila sobre superficie (1.7-3.5s), primeros planos de relojes individuales (3.9-11s), cierre con colección completa y texto promocional (12-15s)",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_humano_nivel": "ninguno",
  "movimiento_producto_nivel": "ninguno",
  "movimiento_real": false,
  "movimiento_artificial": true,
  "solo_movimiento_camara": true,
  "interaccion_persona_producto": null,
  "fondo_estatico": true,
  "fondo_cambia": true,
  "tipo_transiciones": "cortes",
  "usa_fotografias": true,
  "slideshow": true,
  "imagenes_repetidas": false,
  "loops": true,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "zoom_artificial": true,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": 5,
  "duracion_estaticos_total_s": 15.0,
  "tramo_quieto_max_s": 3.0,
  "duracion_dinamica_s": 0,
  "proporcion_dinamica": 0,
  "caracteristicas_recurrentes": [
    "Fotografías estáticas de producto",
    "Cortes abruptos entre escenas",
   
```

Hallazgos:

- 0.0–1.6 s · **Fotografía estática de modelo posando**: Modelo femenina en pose estática con mano en cuello, reloj blanco/dorado visible en muñeca izquierda, camisa beige, fondo desenfocado con flores
- 1.7–3.5 s · **Fotografía de producto estática con zoom artificial**: Colección de 5 relojes alineados horizontalmente sobre superficie reflectante, colores: blanco, marrón, celeste, azul marino, verde. Fondo desenfocado con flores blancas
- 3.9–5.1 s · **Fotografía macro estática**: Primer plano extremo de esfera de reloj verde con números romanos, marca CURREN BLANCHE visible, caja dorada rosa
- 5.2–6.0 s · **Fotografía de producto estática**: Reloj verde completo sobre superficie con flores desenfocadas al fondo, correa de cuero verde
- 6.5–7.0 s · **Fotografía estática con transición por corte**: Reloj marrón/dorado con esfera bicolor (centro dorado, anillo marrón), números romanos
- 7.5–8.5 s · **Fotografía estática de producto**: Reloj celeste/azul claro con correa metálica dorada rosa, esfera plateada con números romanos
- 9.0–10.2 s · **Fotografía estática con elementos decorativos**: Reloj blanco con esfera plateada, flores blancas desenfocadas en primer plano izquierdo
- 10.1–11.0 s · **Fotografía estática de modelo con producto**: Mano femenina con anillos dorados sosteniendo flores blancas, reloj blanco visible en muñeca, camisa beige
- 11.0–11.9 s · **Fotografía macro estática**: Primer plano macro de esfera de reloj celeste con números romanos dorados, marca CURREN BLANCHE
- 11.9–15.0 s · **Loop de secuencia fotográfica con efecto zoom**: Secuencia que se repite: zoom sobre esfera de reloj celeste mostrando colección de 4-6 relojes en miniatura dentro, luego zoom out revelando fila completa de relojes con texto 'CURREN BLANCHE - TU ESTILO NUESTRA PASIÓN'
- 12.4–15.0 s · **Frame final estático prolongado con texto promocional**: Pantalla final estática: 6 relojes alineados horizontalmente, texto overlay 'CURREN BLANCHE / TU ESTILO NUESTRA PASIÓN', fondo con flores desenfocadas

#### Diferencias booleanas

- `congelamientos_prolongados`: OpenAI=False · Claude=True
- `fondo_estatico`: OpenAI=False · Claude=True
- `fotos_pantalla_completa`: OpenAI=False · Claude=True
- `interaccion_persona_producto`: OpenAI=True · Claude=None
- `loops`: OpenAI=False · Claude=True
- `movimiento_real`: OpenAI=True · Claude=False
- `persona_real`: OpenAI=None · Claude=True
- `persona_se_mueve`: OpenAI=True · Claude=False
- `producto_fisico`: OpenAI=None · Claude=True
- `producto_se_mueve`: OpenAI=True · Claude=False
- `slideshow`: OpenAI=False · Claude=True
- `solo_movimiento_camara`: OpenAI=False · Claude=True
- `usa_fotografias`: OpenAI=False · Claude=True
- `zoom_artificial`: OpenAI=False · Claude=True

#### Evidencia visual (JPEG locales)

- t=0.0s · openai_Presentación en muñeca y movimiento leve · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t00.000_openai_Presentación_en_muñeca_y_movimien.jpg`
- t=1.6s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t01.600_openai_fin.jpg`
- t=3.9s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t03.900_openai_fin.jpg`
- t=5.1s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t05.100_openai_fin.jpg`
- t=5.2s · openai_Montaje de planos de producto · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t05.200_openai_Montaje_de_planos_de_producto.jpg`
- t=10.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t10.000_openai_fin.jpg`
- t=10.1s · openai_Uso del reloj y movimiento humano leve · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t10.100_openai_Uso_del_reloj_y_movimiento_humano.jpg`
- t=10.9s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t10.900_openai_fin.jpg`
- t=11.0s · openai_Fundido y composición gráfica · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t11.000_openai_Fundido_y_composición_gráfica.jpg`
- t=12.4s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t12.400_openai_fin.jpg`
- t=15.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t15.000_openai_fin.jpg`
- t=1.7s · claude_Fotografía de producto estática con zoom artificial · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t01.700_claude_Fotografía_de_producto_estática_c.jpg`
- t=3.5s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t03.500_claude_fin.jpg`
- t=6.0s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t06.000_claude_fin.jpg`
- t=6.5s · claude_Fotografía estática con transición por corte · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t06.500_claude_Fotografía_estática_con_transició.jpg`
- t=7.0s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7694527491192540436/t07.000_claude_fin.jpg`

**Conclusión técnica:** Discrepancia fuerte en slideshow: OpenAI=false, Claude=true. OpenAI describe cortes/acercamientos; Claude describe fotografías de producto. Claude afirma fotos/slideshow; OpenAI niega usa_fotografias/slideshow. Falsos negativos de OpenAI en flags booleanos, no ausencia total de hallazgos. OpenAI reportó 7 hallazgos narrativos pero 0 'segmentos problemáticos' porque caracteristica no usa el vocabulario del filtro (usa_fotografias/slideshow/...).

Limitaciones: No se rellamó a los modelos; solo respuestas guardadas.; La etiqueta TRUE/FALSE es afirmación de usuario, no dictamen TikTok verificable en repo.; Las capturas son el JPEG más cercano al timestamp declarado por el modelo.; OpenAI usa etiquetas libres en hallazgos.caracteristica; el filtro Fase2 de 'problemáticos' no las reconoce.

### `7688988842359049492`

- Grupo meta: penalizado_afirmado
- Moderación registrada: penalizado_afirmado_por_usuario (procedencia: indicado por el usuario; evidencia: afirmado_por_usuario)
- Producto/aviso: CURREN 8427 — Imágenes estáticas

#### OpenAI

- Presentación: Relojes en vistas de producto y primeros planos; uno aparece puesto en una muñeca (0.000–12.738 s).
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": true, "producto_se_mueve": true, "interaccion_persona_producto": true, "solo_movimiento_camara": false, "fondo_estatico": false, "fondo_cambia": true, "usa_fotografias": false, "slideshow": false, "imagenes_repetidas": false, "loops": false, "congelamientos_prolongados": false, "fotos_pantalla_completa": false, "zoom_artificial": false, "transiciones_simulan_movimiento": true, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: —
- Fenómenos (heurística sobre respuesta): `{"fotografia_fija_o_insertada": false, "presentacion_varias_fotos_o_diapositivas": false, "congelamiento_fotograma_video": false, "plano_real_poco_movimiento": false, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": true, "movimiento_reloj": true, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=7019

JSON extracto:

```json
{
  "presentacion_reloj": "Relojes en vistas de producto y primeros planos; uno aparece puesto en una muñeca (0.000–12.738 s).",
  "slideshow": false,
  "usa_fotografias": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_real": true,
  "segmentos_fotografia_count": null,
  "confianza_global": 0.76
}
```

Texto original (excerpt):

```
{
  "presentacion_reloj": "Relojes en vistas de producto y primeros planos; uno aparece puesto en una muñeca (0.000–12.738 s).",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_humano_nivel": "bajo",
  "movimiento_producto_nivel": "bajo",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": true,
  "fondo_estatico": false,
  "fondo_cambia": true,
  "tipo_transiciones": "mixta",
  "usa_fotografias": false,
  "slideshow": false,
  "imagenes_repetidas": false,
  "loops": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "zoom_artificial": false,
  "transiciones_simulan_movimiento": true,
  "segmentos_fotografia_count": null,
  "duracion_estaticos_total_s": null,
  "tramo_quieto_max_s": null,
  "duracion_dinamica_s": null,
  "proporcion_dinamica": null,
  "caracteristicas_recurrentes": [
    "Planos cercanos de esferas con números romanos y brazaletes metálicos (0.000–10.121 s).",
    "Vistas frontales centradas de distintas variantes del reloj (1.461–2.500 s, 5.217–6.052 s y 8.243–9.182 s).",
    "Cambio
```

Hallazgos:

- 0.0–1.0 s · **Vista de producto con cambio de encuadre**: Reloj plateado de esfera negra sobre un fondo oscuro con roca; la composición y los reflejos cambian ligeramente.
- 1.0–2.5 s · **Cambio de plano y acercamiento**: La vista inclinada cambia a una vista frontal del reloj, que aumenta gradualmente de tamaño.
- 2.5–3.5 s · **Fundido entre planos**: La vista frontal se superpone con un primer plano de la esfera.
- 3.5–5.112 s · **Detalle y cambio de encuadre**: Primeros planos de la esfera negra, con un cambio a un detalle aún más cerrado y desplazamiento posterior del encuadre.
- 5.112–6.052 s · **Corte y variante de producto**: Cambia a un reloj plateado de esfera blanca, centrado sobre fondo azul oscuro.
- 6.156–7.2 s · **Persona usando el producto**: Una muñeca lleva un reloj negro con detalles dorados; la orientación de la muñeca y del reloj cambia ligeramente.
- 7.304–9.182 s · **Primer plano y corte a variante**: Aparece un detalle de la esfera negra y dorada, seguido de una vista frontal de un reloj dorado con esfera blanca.
- 9.287–10.121 s · **Detalle lateral**: Vista lateral cercana del reloj dorado, con corona y pulsadores visibles.
- 10.225–12.938 s · **Composición de productos y fundido final**: Cuatro variantes del reloj aparecen alineadas con reflejos; después la imagen se oscurece y surge el logotipo.
- 12.938–13.573 s · **Animación gráfica**: Cierre gráfico con el nombre CURREN, un destello y texto inferior que aparece progresivamente.

#### Claude

- Presentación: Secuencia de fotografías de producto de relojes marca CURREN en múltiples variantes (plateado, dorado, bicolor), sobre fondos oscuros con rocas, seguido de tomas en muñeca y grupo de cuatro modelos, finalizando con logo de marca
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": false, "producto_se_mueve": false, "interaccion_persona_producto": false, "solo_movimiento_camara": true, "fondo_estatico": true, "fondo_cambia": true, "usa_fotografias": true, "slideshow": true, "imagenes_repetidas": false, "loops": false, "congelamientos_prolongados": true, "fotos_pantalla_completa": true, "zoom_artificial": true, "transiciones_simulan_movimiento": true, "movimiento_real": false, "movimiento_artificial": true}`
- Null/ausentes: —
- Fenómenos: `{"fotografia_fija_o_insertada": true, "presentacion_varias_fotos_o_diapositivas": true, "congelamiento_fotograma_video": true, "plano_real_poco_movimiento": false, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": false, "movimiento_reloj": false, "interaccion_persona_reloj": false}`
- repair_mode=full parse_error=None raw_text_len=8314

```json
{
  "presentacion_reloj": "Secuencia de fotografías de producto de relojes marca CURREN en múltiples variantes (plateado, dorado, bicolor), sobre fondos oscuros con rocas, seguido de tomas en muñeca y grupo de cuatro modelos, finalizando con logo de marca",
  "slideshow": true,
  "usa_fotografias": true,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_real": false,
  "segmentos_fotografia_count": 8,
  "confianza_global": 0.98
}
```

```
```json
{
  "presentacion_reloj": "Secuencia de fotografías de producto de relojes marca CURREN en múltiples variantes (plateado, dorado, bicolor), sobre fondos oscuros con rocas, seguido de tomas en muñeca y grupo de cuatro modelos, finalizando con logo de marca",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_humano_nivel": "ninguno",
  "movimiento_producto_nivel": "ninguno",
  "movimiento_real": false,
  "movimiento_artificial": true,
  "solo_movimiento_camara": true,
  "interaccion_persona_producto": false,
  "fondo_estatico": true,
  "fondo_cambia": true,
  "tipo_transiciones": "cortes",
  "usa_fotografias": true,
  "slideshow": true,
  "imagenes_repetidas": false,
  "loops": false,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "zoom_artificial": true,
  "transiciones_simulan_movimiento": true,
  "segmentos_fotografia_count": 8,
  "duracion_estaticos_total_s": 13.573,
  "tramo_quieto_max_s": 2.5,
  "duracion_dinamica_s": 0,
  "proporcion_dinamica": 0,
  "caracteristicas_recurrentes": [
    "Fotografías estáticas de producto",
    "Zoom digital progresivo",
    "Cortes entr
```

Hallazgos:

- 0.0–1.461 s · **Fotografía estática con zoom imperceptible**: Reloj plateado con carátula negra sobre rocas oscuras, ángulo diagonal, tres fotogramas casi idénticos con mínimas variaciones de encuadre
- 1.461–3.0 s · **Corte a nueva fotografía estática**: Mismo reloj plateado, cambio de ángulo a vista frontal más directa, fondo idéntico con rocas
- 3.0–3.556 s · **Zoom artificial digital**: Transición con efecto de superposición/desenfoque, zoom rápido hacia la carátula del reloj
- 3.556–5.112 s · **Fotografía macro estática**: Primer plano extremo de la carátula del reloj, detalles de subdiales y fase lunar azul visible, números romanos dorados
- 5.217–6.052 s · **Nueva fotografía estática, cambio de modelo**: Corte abrupto a reloj plateado con carátula blanca, fondo degradado azul oscuro, vista frontal completa
- 6.052–6.26 s · **Fotografía lifestyle con modelo**: Corte a reloj bicolor (dorado/plateado) en muñeca humana con traje negro y camisa blanca
- 6.26–7.2 s · **Fotografía estática de lifestyle**: Misma toma de reloj en muñeca, sin movimiento perceptible del brazo ni del reloj
- 7.304–8.139 s · **Zoom artificial sobre fotografía**: Zoom digital hacia la carátula del reloj en muñeca, enfoque en detalles dorados
- 8.243–9.182 s · **Fotografía estática de variante dorada**: Reloj completamente dorado con carátula blanca, fondo degradado marrón/dorado, vista frontal
- 9.287–10.017 s · **Fotografía de detalle lateral**: Vista lateral del reloj dorado, enfoque en corona y pulsadores, ángulo de perfil
- 10.225–10.5 s · **Fotografía de grupo de productos**: Corte a composición de cuatro relojes alineados sobre superficie reflectante negra con rocas al fondo
- 10.5–12.738 s · **Fotografía estática prolongada**: Misma composición de cuatro relojes, completamente estática, con reflejos idénticos
- 12.738–12.938 s · **Efecto de transición artificial**: Efecto de destello de luz sobre el segundo reloj desde la izquierda
- 12.938–13.573 s · **Pantalla de cierre con marca**: Fundido a logo CURREN con texto 'CURRENT MÉXICO' sobre fondo azul oscuro

#### Diferencias booleanas

- `congelamientos_prolongados`: OpenAI=False · Claude=True
- `fondo_estatico`: OpenAI=False · Claude=True
- `fotos_pantalla_completa`: OpenAI=False · Claude=True
- `interaccion_persona_producto`: OpenAI=True · Claude=False
- `movimiento_real`: OpenAI=True · Claude=False
- `persona_se_mueve`: OpenAI=True · Claude=False
- `producto_se_mueve`: OpenAI=True · Claude=False
- `slideshow`: OpenAI=False · Claude=True
- `solo_movimiento_camara`: OpenAI=False · Claude=True
- `usa_fotografias`: OpenAI=False · Claude=True
- `zoom_artificial`: OpenAI=False · Claude=True

#### Evidencia visual (JPEG locales)

- t=0.0s · openai_Vista de producto con cambio de encuadre · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t00.000_openai_Vista_de_producto_con_cambio_de_e.jpg`
- t=1.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t01.000_openai_fin.jpg`
- t=2.5s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t02.500_openai_fin.jpg`
- t=3.5s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t03.500_openai_fin.jpg`
- t=5.112s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t05.112_openai_fin.jpg`
- t=6.052s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t06.052_openai_fin.jpg`
- t=6.156s · openai_Persona usando el producto · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t06.156_openai_Persona_usando_el_producto.jpg`
- t=7.2s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t07.200_openai_fin.jpg`
- t=7.304s · openai_Primer plano y corte a variante · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t07.304_openai_Primer_plano_y_corte_a_variante.jpg`
- t=9.182s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t09.182_openai_fin.jpg`
- t=9.287s · openai_Detalle lateral · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t09.287_openai_Detalle_lateral.jpg`
- t=10.121s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t10.121_openai_fin.jpg`
- t=10.225s · openai_Composición de productos y fundido final · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t10.225_openai_Composición_de_productos_y_fundid.jpg`
- t=12.938s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t12.938_openai_fin.jpg`
- t=13.573s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t13.573_openai_fin.jpg`
- t=1.461s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t01.461_claude_fin.jpg`
- t=3.0s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7688988842359049492/t03.000_claude_fin.jpg`

**Conclusión técnica:** Discrepancia fuerte en slideshow: OpenAI=false, Claude=true. OpenAI describe cortes/acercamientos; Claude describe fotografías de producto. Claude afirma fotos/slideshow; OpenAI niega usa_fotografias/slideshow. Falsos negativos de OpenAI en flags booleanos, no ausencia total de hallazgos. OpenAI reportó 10 hallazgos narrativos pero 0 'segmentos problemáticos' porque caracteristica no usa el vocabulario del filtro (usa_fotografias/slideshow/...).

Limitaciones: No se rellamó a los modelos; solo respuestas guardadas.; La etiqueta TRUE/FALSE es afirmación de usuario, no dictamen TikTok verificable en repo.; Las capturas son el JPEG más cercano al timestamp declarado por el modelo.; OpenAI usa etiquetas libres en hallazgos.caracteristica; el filtro Fase2 de 'problemáticos' no las reconoce.

### `7687468644309208341`

- Grupo meta: penalizado_afirmado
- Moderación registrada: penalizado_afirmado_por_usuario (procedencia: indicado por el usuario; evidencia: afirmado_por_usuario)
- Producto/aviso: CURREN 9068 — Presentador y producto en imágenes fijas sobre fondo que no cambia

#### OpenAI

- Presentación: Relojes CURREN con motivos florales, mostrados individualmente, en detalle y en grupos sobre fondos decorativos (0.000–15.000 s).
- Bools: `{"persona_real": false, "producto_fisico": null, "persona_se_mueve": false, "producto_se_mueve": true, "interaccion_persona_producto": false, "solo_movimiento_camara": false, "fondo_estatico": true, "fondo_cambia": true, "usa_fotografias": null, "slideshow": null, "imagenes_repetidas": null, "loops": false, "congelamientos_prolongados": false, "fotos_pantalla_completa": null, "zoom_artificial": null, "transiciones_simulan_movimiento": false, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: producto_fisico, usa_fotografias, slideshow, imagenes_repetidas, fotos_pantalla_completa, zoom_artificial
- Fenómenos (heurística sobre respuesta): `{"fotografia_fija_o_insertada": false, "presentacion_varias_fotos_o_diapositivas": false, "congelamiento_fotograma_video": false, "plano_real_poco_movimiento": true, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": false, "movimiento_reloj": true, "interaccion_persona_reloj": false}`
- repair_mode=full parse_error=None raw_text_len=5942

JSON extracto:

```json
{
  "presentacion_reloj": "Relojes CURREN con motivos florales, mostrados individualmente, en detalle y en grupos sobre fondos decorativos (0.000–15.000 s).",
  "slideshow": null,
  "usa_fotografias": null,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": null,
  "persona_se_mueve": false,
  "producto_se_mueve": true,
  "movimiento_real": true,
  "segmentos_fotografia_count": null,
  "confianza_global": 0.8
}
```

Texto original (excerpt):

```
{
  "presentacion_reloj": "Relojes CURREN con motivos florales, mostrados individualmente, en detalle y en grupos sobre fondos decorativos (0.000–15.000 s).",
  "persona_real": false,
  "producto_fisico": null,
  "persona_se_mueve": false,
  "producto_se_mueve": true,
  "movimiento_humano_nivel": "ninguno",
  "movimiento_producto_nivel": "bajo",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": false,
  "fondo_estatico": true,
  "fondo_cambia": true,
  "tipo_transiciones": "mixta",
  "usa_fotografias": null,
  "slideshow": null,
  "imagenes_repetidas": null,
  "loops": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": null,
  "zoom_artificial": null,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": null,
  "duracion_estaticos_total_s": null,
  "tramo_quieto_max_s": null,
  "duracion_dinamica_s": null,
  "proporcion_dinamica": null,
  "caracteristicas_recurrentes": [
    "Relojes con esfera floral y caja de tono dorado (0.000–14.500 s).",
    "Composiciones con flores y telas decorativas (0.000–1.000 s; 5.500–14.500 s).",
    "Variantes de correa y esfer
```

Hallazgos:

- 0.0–0.939 s · **Plano de producto con acercamiento**: Reloj oscuro frontal entre flores; aumenta ligeramente de tamaño en el encuadre.
- 0.939–2.295 s · **Corte y cambio de encuadre**: Cambio a una vista superior de varios relojes de colores dispuestos radialmente sobre una superficie clara.
- 2.399–3.0 s · **Fundido encadenado**: La vista del grupo se mezcla con un primerísimo plano de la esfera floral.
- 3.0–5.0 s · **Detalle y movimiento leve del reloj**: Se muestran detalles de la esfera, las flores y la marca; la aguja fina cambia de posición.
- 5.5–7.0 s · **Retorno de composición**: Reaparece un reloj oscuro frontal en una composición floral semejante a la inicial.
- 7.095–11.686 s · **Variantes de producto y cortes**: Se suceden relojes frontales rojo, azul, claro y oscuro, con fondos florales o textiles de colores coordinados.
- 11.895–12.303 s · **Fundido encadenado**: El reloj oscuro se superpone progresivamente a una fila de cinco relojes.
- 12.303–15.0 s · **Plano final con texto y fundido de salida**: Cinco relojes aparecen alineados; se incorpora la marca y el lema y la imagen se oscurece al final.

#### Claude

- Presentación: Relojes CURREN BLANCHE mostrados en fotografías estáticas de producto con fondos florales decorativos, múltiples variantes de color, transiciones entre escenas mediante cortes y zoom artificial
- Bools: `{"persona_real": false, "producto_fisico": true, "persona_se_mueve": false, "producto_se_mueve": false, "interaccion_persona_producto": false, "solo_movimiento_camara": true, "fondo_estatico": true, "fondo_cambia": true, "usa_fotografias": true, "slideshow": true, "imagenes_repetidas": true, "loops": false, "congelamientos_prolongados": true, "fotos_pantalla_completa": true, "zoom_artificial": true, "transiciones_simulan_movimiento": true, "movimiento_real": false, "movimiento_artificial": true}`
- Null/ausentes: —
- Fenómenos: `{"fotografia_fija_o_insertada": true, "presentacion_varias_fotos_o_diapositivas": true, "congelamiento_fotograma_video": true, "plano_real_poco_movimiento": false, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": false, "movimiento_reloj": false, "interaccion_persona_reloj": false}`
- repair_mode=full parse_error=None raw_text_len=7035

```json
{
  "presentacion_reloj": "Relojes CURREN BLANCHE mostrados en fotografías estáticas de producto con fondos florales decorativos, múltiples variantes de color, transiciones entre escenas mediante cortes y zoom artificial",
  "slideshow": true,
  "usa_fotografias": true,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_real": false,
  "segmentos_fotografia_count": 8,
  "confianza_global": 0.95
}
```

```
```json
{
  "presentacion_reloj": "Relojes CURREN BLANCHE mostrados en fotografías estáticas de producto con fondos florales decorativos, múltiples variantes de color, transiciones entre escenas mediante cortes y zoom artificial",
  "persona_real": false,
  "producto_fisico": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_humano_nivel": "ninguno",
  "movimiento_producto_nivel": "ninguno",
  "movimiento_real": false,
  "movimiento_artificial": true,
  "solo_movimiento_camara": true,
  "interaccion_persona_producto": false,
  "fondo_estatico": true,
  "fondo_cambia": true,
  "tipo_transiciones": "mixta",
  "usa_fotografias": true,
  "slideshow": true,
  "imagenes_repetidas": true,
  "loops": false,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "zoom_artificial": true,
  "transiciones_simulan_movimiento": true,
  "segmentos_fotografia_count": 8,
  "duracion_estaticos_total_s": 15.0,
  "tramo_quieto_max_s": 6.7,
  "duracion_dinamica_s": 0,
  "proporcion_dinamica": 0.0,
  "caracteristicas_recurrentes": [
    "Fotografías de producto estáticas",
    "Fondos florales decorativos (rosas, hortensias, flores blancas)",
    "Relojes
```

Hallazgos:

- 0.0–1.0 s · **Fotografía estática de producto con fondo decorativo**: Reloj individual CURREN con esfera negra y decoración floral, correa negra, sobre fondo con flores beige y blancas desenfocadas
- 1.0–2.5 s · **Fotografía estática con composición múltiple de producto**: Composición radial de 8 relojes CURREN en diferentes colores (azul, negro, rojo, beige) dispuestos en círculo sobre superficie de mármol blanco con flores
- 2.5–3.5 s · **Zoom digital sobre fotografía estática**: Zoom artificial progresivo hacia la esfera del reloj, mostrando detalles del diseño floral grabado y marca CURREN BLANCHE
- 3.5–5.5 s · **Fotografía macro estática de detalles**: Acercamiento extremo a esfera del reloj mostrando detalles: marca CURREN BLANCHE, manecillas doradas, decoración floral blanca, cristales incrustados
- 5.5–7.1 s · **Cambio de escena mediante corte directo entre fotografías**: Transición por corte a reloj individual con esfera negra y flores, fondo con flores beige/naranja desenfocadas
- 7.1–8.5 s · **Fotografía estática de variante de producto**: Reloj con correa roja y esfera dorada sobre fondo rosa con flores, imagen estática
- 8.5–10.5 s · **Fotografía estática con coordinación cromática fondo-producto**: Reloj con correa azul claro y esfera azul sobre fondo con flores azules (hortensias), imagen completamente estática
- 10.5–11.9 s · **Fotografía estática de variante de color**: Reloj con correa beige/rosa claro sobre fondo rosa con flores, imagen estática
- 11.9–12.3 s · **Efecto de transición digital entre fotografías**: Transición con efecto de zoom/desenfoque mostrando múltiples relojes superpuestos
- 12.3–15.0 s · **Fotografía estática final con branding y fade out**: Composición final con 5 relojes alineados horizontalmente sobre superficie de mármol, texto superior 'CURREN BLANCHE - TU TIEMPO / TU ESTILO / NUESTRA PASIÓN', fondo con flores, fade a negro al final

#### Diferencias booleanas

- `congelamientos_prolongados`: OpenAI=False · Claude=True
- `fotos_pantalla_completa`: OpenAI=None · Claude=True
- `imagenes_repetidas`: OpenAI=None · Claude=True
- `movimiento_real`: OpenAI=True · Claude=False
- `producto_fisico`: OpenAI=None · Claude=True
- `producto_se_mueve`: OpenAI=True · Claude=False
- `slideshow`: OpenAI=None · Claude=True
- `solo_movimiento_camara`: OpenAI=False · Claude=True
- `transiciones_simulan_movimiento`: OpenAI=False · Claude=True
- `usa_fotografias`: OpenAI=None · Claude=True
- `zoom_artificial`: OpenAI=None · Claude=True

#### Evidencia visual (JPEG locales)

- t=0.0s · openai_Plano de producto con acercamiento · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t00.000_openai_Plano_de_producto_con_acercamient.jpg`
- t=0.939s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t00.939_openai_fin.jpg`
- t=2.295s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t02.295_openai_fin.jpg`
- t=2.399s · openai_Fundido encadenado · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t02.399_openai_Fundido_encadenado.jpg`
- t=3.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t03.000_openai_fin.jpg`
- t=5.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t05.000_openai_fin.jpg`
- t=5.5s · openai_Retorno de composición · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t05.500_openai_Retorno_de_composición.jpg`
- t=7.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t07.000_openai_fin.jpg`
- t=7.095s · openai_Variantes de producto y cortes · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t07.095_openai_Variantes_de_producto_y_cortes.jpg`
- t=11.686s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t11.686_openai_fin.jpg`
- t=11.895s · openai_Fundido encadenado · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t11.895_openai_Fundido_encadenado.jpg`
- t=12.303s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t12.303_openai_fin.jpg`
- t=15.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t15.000_openai_fin.jpg`
- t=1.0s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t01.000_claude_fin.jpg`
- t=2.5s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t02.500_claude_fin.jpg`
- t=3.5s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/7687468644309208341/t03.500_claude_fin.jpg`

**Conclusión técnica:** Claude afirma fotos/slideshow; OpenAI niega usa_fotografias/slideshow. Falsos negativos de OpenAI en flags booleanos, no ausencia total de hallazgos. OpenAI reportó 8 hallazgos narrativos pero 0 'segmentos problemáticos' porque caracteristica no usa el vocabulario del filtro (usa_fotografias/slideshow/...).

Limitaciones: No se rellamó a los modelos; solo respuestas guardadas.; La etiqueta TRUE/FALSE es afirmación de usuario, no dictamen TikTok verificable en repo.; Las capturas son el JPEG más cercano al timestamp declarado por el modelo.; OpenAI usa etiquetas libres en hallazgos.caracteristica; el filtro Fase2 de 'problemáticos' no las reconoce.

### `7684497442854718740`

- Grupo meta: penalizado_afirmado
- Moderación registrada: penalizado_afirmado_por_usuario (procedencia: indicado por el usuario; evidencia: evidencia_parcial_documental)
- Producto/aviso: CURREN 8106 — Imágenes estáticas; apelación rechazada

#### OpenAI

- Presentación: Relojes CURREN en la muñeca de un hombre y en planos de producto, detalles y agrupaciones (0.000–12.207 s).
- Bools: `{"persona_real": null, "producto_fisico": null, "persona_se_mueve": true, "producto_se_mueve": true, "interaccion_persona_producto": true, "solo_movimiento_camara": false, "fondo_estatico": true, "fondo_cambia": true, "usa_fotografias": false, "slideshow": false, "imagenes_repetidas": false, "loops": false, "congelamientos_prolongados": false, "fotos_pantalla_completa": false, "zoom_artificial": false, "transiciones_simulan_movimiento": false, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: persona_real, producto_fisico
- Fenómenos (heurística sobre respuesta): `{"fotografia_fija_o_insertada": false, "presentacion_varias_fotos_o_diapositivas": false, "congelamiento_fotograma_video": false, "plano_real_poco_movimiento": true, "movimiento_camara": false, "movimiento_fondo": true, "movimiento_persona": true, "movimiento_reloj": true, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=6455

JSON extracto:

```json
{
  "presentacion_reloj": "Relojes CURREN en la muñeca de un hombre y en planos de producto, detalles y agrupaciones (0.000–12.207 s).",
  "slideshow": false,
  "usa_fotografias": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_real": true,
  "segmentos_fotografia_count": null,
  "confianza_global": 0.77
}
```

Texto original (excerpt):

```
{
  "presentacion_reloj": "Relojes CURREN en la muñeca de un hombre y en planos de producto, detalles y agrupaciones (0.000–12.207 s).",
  "persona_real": null,
  "producto_fisico": null,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_humano_nivel": "bajo",
  "movimiento_producto_nivel": "bajo",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": true,
  "fondo_estatico": true,
  "fondo_cambia": true,
  "tipo_transiciones": "mixta",
  "usa_fotografias": false,
  "slideshow": false,
  "imagenes_repetidas": false,
  "loops": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": false,
  "zoom_artificial": false,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": null,
  "duracion_estaticos_total_s": null,
  "tramo_quieto_max_s": null,
  "duracion_dinamica_s": null,
  "proporcion_dinamica": null,
  "caracteristicas_recurrentes": [
    "Relojes de brazalete metálico y esferas claras u oscuras (0.000–12.207 s).",
    "Fondos oscuros y superficies reflectantes en planos de producto (1.252–2.295 s; 9.287–12.207 s).",
    "Encuadres cercanos y c
```

Hallazgos:

- 0.0–1.147 s · **Interacción y movimiento humano leve**: Un hombre con traje lleva un reloj de esfera clara y acerca la otra mano al puño.
- 1.252–2.295 s · **Plano de producto con acercamiento**: Reloj plateado de esfera clara, frontal, sobre fondo azul oscuro con reflejo.
- 2.5–3.5 s · **Corte a detalle y variación de luz**: Detalle de la esfera clara con marca, agujas y fecha.
- 3.548–4.696 s · **Plano de producto casi quieto**: Reloj claro inclinado sobre una superficie oscura texturizada.
- 4.8–5.843 s · **Corte y acercamiento**: Reloj frontal con esfera negra y brazalete plateado.
- 5.947–7.0 s · **Interacción y acercamiento**: Primer plano de un reloj negro en la muñeca de una persona con traje; la otra mano está junto al puño.
- 7.5–9.182 s · **Cambio de ángulo y corte**: Detalle de un reloj negro que cambia de orientación, seguido de un detalle de la tapa trasera plateada.
- 9.287–12.103 s · **Agrupaciones de producto**: Primero aparecen dos relojes frontales y luego cuatro relojes sobre una superficie reflectante.
- 12.207–13.355 s · **Fundido y gráfico superpuesto**: Aparece el logotipo CURREN MÉXICO sobre los relojes y después queda sobre fondo oscuro.

#### Claude

- Presentación: Secuencia mixta: persona con reloj en muñeca (0-1.1s, 5.9-7.5s), fotografías de producto aislado en fondos estáticos (1.2-5.9s, 7.5-12.2s), cierre con logo de marca (12.2-13.4s)
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": false, "producto_se_mueve": false, "interaccion_persona_producto": true, "solo_movimiento_camara": true, "fondo_estatico": true, "fondo_cambia": true, "usa_fotografias": true, "slideshow": true, "imagenes_repetidas": true, "loops": false, "congelamientos_prolongados": true, "fotos_pantalla_completa": true, "zoom_artificial": true, "transiciones_simulan_movimiento": false, "movimiento_real": false, "movimiento_artificial": true}`
- Null/ausentes: —
- Fenómenos: `{"fotografia_fija_o_insertada": true, "presentacion_varias_fotos_o_diapositivas": true, "congelamiento_fotograma_video": true, "plano_real_poco_movimiento": false, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": false, "movimiento_reloj": false, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=7936

```json
{
  "presentacion_reloj": "Secuencia mixta: persona con reloj en muñeca (0-1.1s, 5.9-7.5s), fotografías de producto aislado en fondos estáticos (1.2-5.9s, 7.5-12.2s), cierre con logo de marca (12.2-13.4s)",
  "slideshow": true,
  "usa_fotografias": true,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_real": false,
  "segmentos_fotografia_count": 8,
  "confianza_global": 0.95
}
```

```
```json
{
  "presentacion_reloj": "Secuencia mixta: persona con reloj en muñeca (0-1.1s, 5.9-7.5s), fotografías de producto aislado en fondos estáticos (1.2-5.9s, 7.5-12.2s), cierre con logo de marca (12.2-13.4s)",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": false,
  "producto_se_mueve": false,
  "movimiento_humano_nivel": "bajo",
  "movimiento_producto_nivel": "ninguno",
  "movimiento_real": false,
  "movimiento_artificial": true,
  "solo_movimiento_camara": true,
  "interaccion_persona_producto": true,
  "fondo_estatico": true,
  "fondo_cambia": true,
  "tipo_transiciones": "cortes",
  "usa_fotografias": true,
  "slideshow": true,
  "imagenes_repetidas": true,
  "loops": false,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "zoom_artificial": true,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": 8,
  "duracion_estaticos_total_s": 11.1,
  "tramo_quieto_max_s": 2.7,
  "duracion_dinamica_s": 2.3,
  "proporcion_dinamica": 0.17,
  "caracteristicas_recurrentes": [
    "Mismo modelo de reloj CURREN repetido en múltiples ángulos",
    "Fondos oscuros uniformes (negro/azul oscuro)",
    "Iluminación de es
```

Hallazgos:

- 0.0–1.147 s · **Segmento con persona real**: Hombre en traje azul oscuro con reloj plateado en muñeca izquierda, ajustando la correa con mano derecha. Pose estática, fondo oscuro difuminado
- 1.252–2.295 s · **Fotografía de producto estática**: Reloj plateado CURREN con esfera blanca, brazalete metálico, sobre fondo azul oscuro con reflejo inferior. Producto centrado, iluminación lateral
- 2.5–3.548 s · **Zoom artificial sobre fotografía**: Zoom progresivo sobre esfera del reloj CURREN, mostrando detalles de manecillas, índices y texto QUARTZ. Fondo gradiente azul-blanco
- 3.548–4.8 s · **Fotografía de producto estática**: Reloj plateado CURREN con esfera blanca sobre superficie negra texturizada, fondo degradado gris-negro. Ángulo 3/4, iluminación cenital
- 4.8–5.947 s · **Congelamiento prolongado / imagen repetida**: Mismo reloj plateado, mismo ángulo y fondo que segmento anterior. Sin variación perceptible
- 5.947–7.5 s · **Segmento con persona real (segundo modelo)**: Hombre en traje azul con reloj negro CURREN en muñeca, ajustando correa. Fondo difuminado cálido. Pose similar a segmento inicial pero reloj diferente (negro vs plateado)
- 7.5–8.451 s · **Fotografía de producto estática**: Reloj negro CURREN con esfera negra, brazalete metálico negro, sobre fondo azul oscuro. Ángulo frontal, iluminación lateral dramática
- 8.451–9.287 s · **Fotografía de producto estática (vista trasera)**: Reverso del reloj negro mostrando tapa trasera grabada con logo CURREN, texto '30M WATER' y 'QUARTZ'. Fondo azul oscuro
- 9.287–11.686 s · **Fotografía de catálogo multi-producto**: Composición de 2 relojes (9.287-10s), luego 4 relojes (10-11.686s) CURREN en fila: plateado esfera blanca, plateado esfera negra, negro esfera negra, plateado esfera negra. Fondo negro con reflejos
- 11.686–12.207 s · **Congelamiento prolongado**: Misma composición de 4 relojes, sin cambios visuales
- 12.207–12.521 s · **Transición con overlay de marca**: Aparición gradual de logo 'CURREN MÉXICO' sobre la imagen de 4 relojes mediante fundido
- 12.521–13.355 s · **Pantalla final de marca estática**: Pantalla con logo 'CURREN MÉXICO' centrado, texto 'MÁS QUE RELOJES ES PARTE DE TI', fondo azul oscuro uniforme

#### Diferencias booleanas

- `congelamientos_prolongados`: OpenAI=False · Claude=True
- `fotos_pantalla_completa`: OpenAI=False · Claude=True
- `imagenes_repetidas`: OpenAI=False · Claude=True
- `movimiento_real`: OpenAI=True · Claude=False
- `persona_real`: OpenAI=None · Claude=True
- `persona_se_mueve`: OpenAI=True · Claude=False
- `producto_fisico`: OpenAI=None · Claude=True
- `producto_se_mueve`: OpenAI=True · Claude=False
- `slideshow`: OpenAI=False · Claude=True
- `solo_movimiento_camara`: OpenAI=False · Claude=True
- `usa_fotografias`: OpenAI=False · Claude=True
- `zoom_artificial`: OpenAI=False · Claude=True

#### Evidencia visual (JPEG locales)

- t=0.0s · openai_Interacción y movimiento humano leve · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t00.000_openai_Interacción_y_movimiento_humano_l.jpg`
- t=1.147s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t01.147_openai_fin.jpg`
- t=1.252s · openai_Plano de producto con acercamiento · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t01.252_openai_Plano_de_producto_con_acercamient.jpg`
- t=2.295s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t02.295_openai_fin.jpg`
- t=2.5s · openai_Corte a detalle y variación de luz · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t02.500_openai_Corte_a_detalle_y_variación_de_lu.jpg`
- t=3.5s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t03.500_openai_fin.jpg`
- t=3.548s · openai_Plano de producto casi quieto · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t03.548_openai_Plano_de_producto_casi_quieto.jpg`
- t=4.696s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t04.696_openai_fin.jpg`
- t=4.8s · openai_Corte y acercamiento · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t04.800_openai_Corte_y_acercamiento.jpg`
- t=5.843s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t05.843_openai_fin.jpg`
- t=5.947s · openai_Interacción y acercamiento · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t05.947_openai_Interacción_y_acercamiento.jpg`
- t=7.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t07.000_openai_fin.jpg`
- t=7.5s · openai_Cambio de ángulo y corte · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t07.500_openai_Cambio_de_ángulo_y_corte.jpg`
- t=9.182s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t09.182_openai_fin.jpg`
- t=9.287s · openai_Agrupaciones de producto · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t09.287_openai_Agrupaciones_de_producto.jpg`
- t=12.103s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t12.103_openai_fin.jpg`
- t=12.207s · openai_Fundido y gráfico superpuesto · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t12.207_openai_Fundido_y_gráfico_superpuesto.jpg`
- t=13.355s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/7684497442854718740/t13.355_openai_fin.jpg`

**Conclusión técnica:** Discrepancia fuerte en slideshow: OpenAI=false, Claude=true. OpenAI describe cortes/acercamientos; Claude describe fotografías de producto. Claude afirma fotos/slideshow; OpenAI niega usa_fotografias/slideshow. Falsos negativos de OpenAI en flags booleanos, no ausencia total de hallazgos. OpenAI reportó 9 hallazgos narrativos pero 0 'segmentos problemáticos' porque caracteristica no usa el vocabulario del filtro (usa_fotografias/slideshow/...).

Limitaciones: No se rellamó a los modelos; solo respuestas guardadas.; La etiqueta TRUE/FALSE es afirmación de usuario, no dictamen TikTok verificable en repo.; Las capturas son el JPEG más cercano al timestamp declarado por el modelo.; OpenAI usa etiquetas libres en hallazgos.caracteristica; el filtro Fase2 de 'problemáticos' no las reconoce.

## Grupo TRUE (afirmado carpeta)

n=13.

| ID | OA slideshow | CL slideshow | OA fotos | CL fotos | OA persona_mueve | CL persona_mueve |
|---|---|---|---|---|---|---|
| `28cde7bc28dd…` | False | True | False | True | True | True |
| `2a31cf095a32…` | False | True | False | True | True | True |
| `3a9500ad9987…` | False | True | False | True | None | False |
| `4f0e309c655f…` | None | True | None | True | True | True |
| `53753fd2a494…` | None | True | None | True | True | True |
| `5c44baf3eb4e…` | None | True | None | True | True | False |
| `72fbd508152e…` | False | True | False | True | True | False |
| `87133ec32c29…` | False | True | False | True | True | True |
| `87a92295413d…` | None | True | None | True | True | True |
| `bd5189595eff…` | None | True | None | True | True | False |
| `d4eef6fa831a…` | None | True | None | True | True | True |
| `e606325d753b…` | False | True | False | True | True | True |
| `e9a918652cbe…` | False | True | False | True | True | True |

### Caso especial `87a92295413dc441eff85a33f4ef617f`

### `87a92295413dc441eff85a33f4ef617f`

- Grupo meta: aprobado_afirmado
- Moderación registrada: aprobado_afirmado_carpeta_TRUE (procedencia: etiqueta de carpeta TRUE (no dictamen TikTok verificable en repo); evidencia: afirmado_por_usuario)
- Producto/aviso: None — None

#### OpenAI

- Presentación: Relojes CURREN en muñeca, primeros planos y composiciones de varias versiones.
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": true, "producto_se_mueve": true, "interaccion_persona_producto": true, "solo_movimiento_camara": false, "fondo_estatico": true, "fondo_cambia": true, "usa_fotografias": null, "slideshow": null, "imagenes_repetidas": false, "loops": false, "congelamientos_prolongados": false, "fotos_pantalla_completa": null, "zoom_artificial": null, "transiciones_simulan_movimiento": true, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: usa_fotografias, slideshow, fotos_pantalla_completa, zoom_artificial
- Fenómenos (heurística sobre respuesta): `{"fotografia_fija_o_insertada": false, "presentacion_varias_fotos_o_diapositivas": false, "congelamiento_fotograma_video": false, "plano_real_poco_movimiento": false, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": true, "movimiento_reloj": true, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=6036

JSON extracto:

```json
{
  "presentacion_reloj": "Relojes CURREN en muñeca, primeros planos y composiciones de varias versiones.",
  "slideshow": null,
  "usa_fotografias": null,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": null,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_real": true,
  "segmentos_fotografia_count": null,
  "confianza_global": 0.8
}
```

Texto original (excerpt):

```
{
  "presentacion_reloj": "Relojes CURREN en muñeca, primeros planos y composiciones de varias versiones.",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": true,
  "producto_se_mueve": true,
  "movimiento_humano_nivel": "bajo",
  "movimiento_producto_nivel": "bajo",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": true,
  "fondo_estatico": true,
  "fondo_cambia": true,
  "tipo_transiciones": "mixta",
  "usa_fotografias": null,
  "slideshow": null,
  "imagenes_repetidas": false,
  "loops": false,
  "congelamientos_prolongados": false,
  "fotos_pantalla_completa": null,
  "zoom_artificial": null,
  "transiciones_simulan_movimiento": true,
  "segmentos_fotografia_count": null,
  "duracion_estaticos_total_s": null,
  "tramo_quieto_max_s": null,
  "duracion_dinamica_s": null,
  "proporcion_dinamica": null,
  "caracteristicas_recurrentes": [
    "Relojes rectangulares con brazalete metálico y marca CURREN: 0.000–12.000 s.",
    "Vistas frontales centradas de distintas variantes: 1.500–2.000 s, 4.000–5.217 s y 7.500–8.660 s.",
    "Franjas negras superiores e inferiores: 0.000–15.017 s
```

Hallazgos:

- 0.0–1.0 s · **Movimiento humano e interacción con el reloj llevado en la muñeca**: Una persona con traje lleva un reloj verde y bicolor mientras mueve las manos junto al puño.
- 1.5–3.5 s · **Cambio de plano y acercamiento aparente**: Vista frontal del reloj verde seguida de un primerísimo plano de la esfera; el encuadre aumenta ligeramente dentro de cada vista.
- 4.0–5.217 s · **Cambio de variante y fundido aparente**: Una variante plateada y negra da paso a una bicolor con esfera blanca sobre un fondo claro.
- 5.322–6.0 s · **Movimiento humano y desplazamiento del reloj en la muñeca**: Dos personas acercan las manos y se saludan; una lleva un reloj negro.
- 6.5–8.66 s · **Cambio de plano y acercamiento aparente**: Detalle lateral de la caja y la corona, seguido de una vista frontal de un reloj azul.
- 8.765–10.0 s · **Movimiento aparente de composición**: Dos variantes aparecen juntas en una composición dividida que se desplaza lateralmente.
- 10.443–12.5 s · **Composición de producto y fundido**: Cuatro relojes se presentan alineados; después la imagen se oscurece y aparece el logotipo.
- 12.5–15.017 s · **Gráfico final con aparición de texto y fundido**: Pantalla de marca sobre fondo azul oscuro; aparece el texto y luego la imagen se desvanece a negro.

#### Claude

- Presentación: Combinación de persona real usando el reloj (0-1.5s, 5.3-6s), fotografías de producto sobre fondos texturizados (1.5-5.2s, 6.5-12.3s) y pantalla final de marca (12.3-15s)
- Bools: `{"persona_real": true, "producto_fisico": true, "persona_se_mueve": true, "producto_se_mueve": false, "interaccion_persona_producto": true, "solo_movimiento_camara": false, "fondo_estatico": false, "fondo_cambia": true, "usa_fotografias": true, "slideshow": true, "imagenes_repetidas": true, "loops": false, "congelamientos_prolongados": true, "fotos_pantalla_completa": true, "zoom_artificial": true, "transiciones_simulan_movimiento": false, "movimiento_real": true, "movimiento_artificial": true}`
- Null/ausentes: —
- Fenómenos: `{"fotografia_fija_o_insertada": true, "presentacion_varias_fotos_o_diapositivas": true, "congelamiento_fotograma_video": true, "plano_real_poco_movimiento": false, "movimiento_camara": true, "movimiento_fondo": true, "movimiento_persona": true, "movimiento_reloj": false, "interaccion_persona_reloj": true}`
- repair_mode=full parse_error=None raw_text_len=7078

```json
{
  "presentacion_reloj": "Combinación de persona real usando el reloj (0-1.5s, 5.3-6s), fotografías de producto sobre fondos texturizados (1.5-5.2s, 6.5-12.3s) y pantalla final de marca (12.3-15s)",
  "slideshow": true,
  "usa_fotografias": true,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "persona_se_mueve": true,
  "producto_se_mueve": false,
  "movimiento_real": true,
  "segmentos_fotografia_count": 8,
  "confianza_global": 0.95
}
```

```
```json
{
  "presentacion_reloj": "Combinación de persona real usando el reloj (0-1.5s, 5.3-6s), fotografías de producto sobre fondos texturizados (1.5-5.2s, 6.5-12.3s) y pantalla final de marca (12.3-15s)",
  "persona_real": true,
  "producto_fisico": true,
  "persona_se_mueve": true,
  "producto_se_mueve": false,
  "movimiento_humano_nivel": "bajo",
  "movimiento_producto_nivel": "ninguno",
  "movimiento_real": true,
  "movimiento_artificial": true,
  "solo_movimiento_camara": false,
  "interaccion_persona_producto": true,
  "fondo_estatico": false,
  "fondo_cambia": true,
  "tipo_transiciones": "cortes",
  "usa_fotografias": true,
  "slideshow": true,
  "imagenes_repetidas": true,
  "loops": false,
  "congelamientos_prolongados": true,
  "fotos_pantalla_completa": true,
  "zoom_artificial": true,
  "transiciones_simulan_movimiento": false,
  "segmentos_fotografia_count": 8,
  "duracion_estaticos_total_s": 10.8,
  "tramo_quieto_max_s": 1.9,
  "duracion_dinamica_s": 1.5,
  "proporcion_dinamica": 0.1,
  "caracteristicas_recurrentes": [
    "Fotografías estáticas de producto",
    "Fondos texturizados (mármol, tela, piedra)",
    "Mismo modelo de reloj en diferentes colores",
    "C
```

Hallazgos:

- 0.0–1.5 s · **Segmento con persona real**: Persona con traje verde oscuro ajustando reloj dorado/verde en su muñeca. Manos en movimiento natural, fondo interior desenfocado
- 1.5–2.5 s · **Fotografía de producto estática**: Reloj dorado/plateado con esfera verde sobre fondo de tela verde arrugada. Imagen completamente estática
- 2.5–4.0 s · **Zoom digital sobre fotografía**: Zoom artificial sobre esfera del reloj verde. Acercamiento digital progresivo sin movimiento de cámara real
- 4.0–5.2 s · **Fotografía de producto estática**: Reloj plateado con esfera negra sobre fondo de piedra negra con vetas. Completamente estático
- 4.486–5.217 s · **Fotografía de producto estática**: Reloj dorado/plateado con esfera blanca sobre fondo de mármol gris. Transición por corte
- 5.322–6.0 s · **Segmento con personas reales**: Dos manos ejecutivas realizando apretón de manos, reloj negro visible en muñeca izquierda. Movimiento de blur indica acción real
- 6.5–7.5 s · **Fotografía macro estática**: Acercamiento extremo a corona y lateral del reloj plateado. Imagen estática de detalle
- 7.5–8.556 s · **Fotografía de producto estática**: Reloj plateado con esfera azul sobre fondo de tela azul arrugada. Completamente estático
- 8.765–10.0 s · **Composición comparativa estática**: Pantalla dividida mostrando dos relojes lado a lado (dorado/blanco y plateado/negro). Imagen estática
- 10.443–12.104 s · **Fotografía de catálogo estática**: Cuatro relojes alineados horizontalmente sobre superficie reflectante negra. Imagen completamente estática
- 12.104–12.321 s · **Fotografía con overlay de marca**: Mismo encuadre de cuatro relojes con logo CURREN superpuesto en el centro
- 12.321–15.017 s · **Pantalla final de marca estática**: Pantalla de marca CURREN con texto 'MÁS QUE RELOJES / ES PARTE DE TI' sobre fondo azul oscuro degradado. Completamente estático

#### Diferencias booleanas

- `congelamientos_prolongados`: OpenAI=False · Claude=True
- `fondo_estatico`: OpenAI=True · Claude=False
- `fotos_pantalla_completa`: OpenAI=None · Claude=True
- `imagenes_repetidas`: OpenAI=False · Claude=True
- `producto_se_mueve`: OpenAI=True · Claude=False
- `slideshow`: OpenAI=None · Claude=True
- `transiciones_simulan_movimiento`: OpenAI=True · Claude=False
- `usa_fotografias`: OpenAI=None · Claude=True
- `zoom_artificial`: OpenAI=None · Claude=True

#### Evidencia visual (JPEG locales)

- t=0.0s · openai_Movimiento humano e interacción con el reloj llevado en la muñeca · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t00.000_openai_Movimiento_humano_e_interacción_c.jpg`
- t=1.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t01.000_openai_fin.jpg`
- t=1.5s · openai_Cambio de plano y acercamiento aparente · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t01.500_openai_Cambio_de_plano_y_acercamiento_ap.jpg`
- t=3.5s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t03.500_openai_fin.jpg`
- t=4.0s · openai_Cambio de variante y fundido aparente · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t04.000_openai_Cambio_de_variante_y_fundido_apar.jpg`
- t=5.217s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t05.217_openai_fin.jpg`
- t=5.322s · openai_Movimiento humano y desplazamiento del reloj en la muñeca · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t05.322_openai_Movimiento_humano_y_desplazamient.jpg`
- t=6.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t06.000_openai_fin.jpg`
- t=6.5s · openai_Cambio de plano y acercamiento aparente · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t06.500_openai_Cambio_de_plano_y_acercamiento_ap.jpg`
- t=8.66s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t08.660_openai_fin.jpg`
- t=8.765s · openai_Movimiento aparente de composición · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t08.765_openai_Movimiento_aparente_de_composició.jpg`
- t=10.0s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t10.000_openai_fin.jpg`
- t=10.443s · openai_Composición de producto y fundido · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t10.443_openai_Composición_de_producto_y_fundido.jpg`
- t=12.5s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t12.500_openai_fin.jpg`
- t=15.017s · openai_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t15.017_openai_fin.jpg`
- t=2.5s · claude_fin · `evaluacion/marco21_ia_auditoria_visual/87a92295413dc441eff85a33f4ef617f/t02.500_claude_fin.jpg`

**Conclusión técnica:** Marco 2.0.0 midió tramo quieto ~1.88 s y riesgo técnico 46.95 (revisar). OpenAI slideshow=None; Claude slideshow=True. Claude describe fotos de producto + persona; OpenAI describe cambios de plano/interacción. No se usa la carpeta TRUE como prueba de aceptación TikTok.

Limitaciones: No se rellamó a los modelos; solo respuestas guardadas.; La etiqueta TRUE/FALSE es afirmación de usuario, no dictamen TikTok verificable en repo.; Las capturas son el JPEG más cercano al timestamp declarado por el modelo.; OpenAI usa etiquetas libres en hallazgos.caracteristica; el filtro Fase2 de 'problemáticos' no las reconoce.

## Separación de fenómenos (no usar slideshow como cajón)

| Fenómeno | Definición operativa |
|---|---|
| Fotografía fija / imagen insertada | Imagen sin microvariación de sujeto; catálogo |
| Presentación / diapositivas | Varias fotos o planos quietos separados por cortes |
| Congelamiento de fotograma | Mismo frame de video sostenido |
| Plano real con poco movimiento | Persona/producto reales, movimiento mínimo |
| Movimiento de cámara | Paneo/zoom/encuadre sin mover el reloj |
| Movimiento del fondo | Fondo cambia independientemente |
| Movimiento de persona | Gestos/cuerpo |
| Movimiento del reloj | Producto se desplaza/gira físicamente |
| Interacción persona–reloj | Mano ajusta/señala/lleva el reloj |

OpenAI y Claude **no** usan consistentemente estas categorías; por eso `slideshow` choca.
