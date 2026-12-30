# Marco

Aplicación local para revisar un video de relojes antes de publicarlo en TikTok Shop México. Mide fotogramas fijos, el movimiento del presentador, cortes de plano, texto en pantalla y silencio.

No aprueba videos y no habla en nombre de TikTok.

## Qué necesitas

- Python 3.12
- Node.js 20
- FFmpeg y ffprobe
- Tesseract con español e inglés
- `libegl1` (MediaPipe lo usa para el presentador y las manos; no sale nada del equipo)

En esta máquina FFmpeg ya está en el sistema. Tesseract puede no estar: el proyecto incluye `scripts/install_tesseract_local.sh`, que lo deja en `tools/tesseract` sin permisos de administrador.

## Instalación

```bash
cd /ruta/a/testvideos
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env
chmod +x scripts/*.sh
./scripts/install_tesseract_local.sh
cd frontend && npm install --legacy-peer-deps && cd ..
```

## Ejecutar

Un solo proceso, solo en esta máquina:

```bash
./scripts/run.sh
```

Abre http://127.0.0.1:8000

Para desarrollar la interfaz con recarga (backend + frontend juntos):

```bash
./scripts/dev.sh
```

Backend en http://127.0.0.1:8000 y frontend en http://127.0.0.1:5173 (envía `/api` al puerto 8000). Ctrl+C detiene ambos.

## Pruebas

```bash
cd backend && ../.venv/bin/python -m pytest
cd frontend && npm test
```

Las pruebas de video generan MP4 reales con FFmpeg. Cubren una foto sostenida, movimiento continuo, una presentación de fotos, cambios de plano, una pantalla final, un tramo negro, un archivo sin audio, un reloj que cambia de color y un archivo corrupto.

También hay dos perfiles de regresión, construidos aquí y no con los archivos de la cuenta. Uno mantiene una pantalla final corta y un salto de color en el centro. El otro es movimiento continuo más el texto «WATER REEISTANT». No se usan para ajustar los umbrales.

## Puntuación

Hay cuatro cifras distintas:

- **Gravedad técnica** de un tramo de píxeles quietos: `min(100, duración del tramo / sat_hold_s × 100)`. Con el valor por defecto de 4 s, un tramo de 1,67 s queda cerca de 42. Describe ese tramo. No fija sola el riesgo global.
- **Confianza del detector**: calidad del muestreo y acuerdo entre MAD y flujo. No es la probabilidad de una sanción.
- **Riesgo visual que entra al global**. Si dentro de un mismo plano se mueve una persona o su mano, una pantalla final, un tramo de píxeles quietos o un bucle corto no ponen el piso: el riesgo visual queda en la suma de componentes. Si no hay ese movimiento, el riesgo de fotograma fijo sí pone el piso (62 como mínimo en un video de 8 s o más; si no, `min(100, segundos sin movimiento local / 4 × 100)`). Un clip de menos de 8 s cuyo movimiento no cabe en una homografía de toda la foto no usa ese piso.
- **Riesgo global estimado**: el máximo entre el promedio ponderado de los módulos y esa gravedad. Un QR (70), un teléfono o un enlace (60) o una marca de otra plataforma (55) también pueden fijar el piso. No dependen de la duración.

El movimiento del presentador se mide a 4 muestras por segundo. Es movimiento real si la pose normalizada (hombros, codos, muñecas y cadera) cambia con mediana de al menos 0,09 en dos pares del mismo plano, o 0,15 en un solo par, o si la mano cambia con mediana de al menos 0,15 en dos pares. Por debajo de eso, en los videos penalizados de esta cuenta la pose se queda cerca de 0,03: es una foto. El corte 0,09 está en el hueco entre esos grupos. Con 18 videos el margen es fino (el penalizado más alto midió cerca de 0,086). No es una validación externa.

Antes, el riesgo global era solo el promedio. Un cierre casi estático de 12,52 s a 14,19 s (1,67 s) quedaba por debajo de los 3 s que suben la categoría visual, aportaba unos 15 puntos por duración y unos 6 por proporción, y al mezclarlo con módulos bajos el informe podía mostrar cerca de 19/100. El hallazgo existía, pero el promedio lo tapaba. El piso nuevo impide que el promedio baje de la gravedad de ese hallazgo. La categoría sigue usando la suma de componentes, el patrón de presentación y `high_hold_s`. Un tramo más corto que ese umbral permanece en «revisar». No se bajó el umbral para que ese video coincidiera con la sanción.

El resultado de moderación se anota a mano en el informe y queda en el historial: `pendiente`, `sancionado` o `sin_sancion_conocida`. Marco no consulta a TikTok. El informe medido y el archivo original no se reescriben al guardar esa etiqueta. Cada análisis nuevo guarda la versión del detector (`2.0.0`); los informes anteriores se dejan como estaban.

Un texto que coincide con el léxico sigue siendo una afirmación a verificar, no una frase falsa. Un parecido de una o dos letras, como «WATER REEISTANT» frente a «water resistant», es una alerta de posible error de texto y no suma los 20 puntos de una afirmación exacta.

Dos ejemplos etiquetados no bastan para entrenar ni para validar un predictor de sanciones. Los umbrales se calibran a mano en Ajustes cuando haya más resultados anotados. El informe avisa y ayuda a corregir. No aprueba un video y no garantiza que TikTok no lo vaya a sancionar.

## Análisis

Al pulsar **Analizar**, Marco corre primero el motor local: OpenCV, FFmpeg, OCR, pose y manos. Ese motor mide fotogramas fijos, movimiento del presentador, cortes, texto y silencio. Si no hay fotos de la ficha, el riesgo global sale solo de ese motor.

Si pegas un enlace, subes fotos de tu publicación, o ambas, Marco compara el producto del video con la ficha. Ningún score aprueba el video ni habla en nombre de TikTok.

### Flujo actual

1. Carga el video. El original no se reescribe.
2. Opcional: pega **un** enlace de la ficha, por ejemplo `https://www.relojescurrenmexico.com.mx/producto/curren-8321-dorado/` o un enlace corto de TikTok Shop como `https://vt.tiktok.com/…`.
3. Pulsa **Cargar fotos**. En TikTok Shop se lee el JSON de la página (`__MODERN_ROUTER_DATA__` o `__MODERN_SSR_DATA__`) y se juntan la galería y las fotos de cada variante, sin repetir el mismo `uri`. Si ese JSON no se puede leer, se usa la extracción genérica. Se descartan logotipos, banners, iconos, fotos de otros productos y duplicados.
4. También puedes subir **una sola** imagen de referencia de los relojes, normalmente la fila con todas las variantes. Marco extrae de esa foto el diseño y el tamaño de cada reloj. Si además hay enlace, los nombres salen de `sale_props` y la imagen manda en lo visual.
5. Opcional: pega **Prompt con el que se generó el video**. Queda guardado en el informe.
6. Con fotos de la ficha, Marco barre el video a unos 10 fotogramas por segundo para no saltarse un alzado corto. Sin fotos, el muestreo es más espaciado.
7. La revisión local de la esfera compara logotipo, números e índices de cada primer plano con la foto del mismo SKU.
8. El doble juez corre en paralelo: `claude-opus-5-6` como juez principal y `gpt-5.4` como segunda opinión. Cada cuadro se manda con la foto de la misma variante. El juez revisa letra por letra el logotipo (por ejemplo que se lea CURREN y no CUKREN), la orientación del logotipo en la esfera, la forma de los números, los índices, las agujas y el bisel.
9. Un cuadro queda marcado si lo marca la revisión local, el juez principal o el segundo juez. El informe dice qué juez lo marcó, su razón y si coincidieron.
10. El riesgo de producto pone piso al riesgo global cuando hay un desajuste de diseño. El informe muestra el lado a lado, los problemas, la plantilla de corrección y, debajo, el análisis del prompt.
11. Si hay `OPENAI_API_KEY`, el prompt corregido se pide con el informe, las fotos, los cuadros marcados y el prompt original. Ese paso no depende de `AI_PROVIDER` ni del interruptor «Permitir enviar fotogramas»: esos controles son del módulo de video. Dreamina y Seedance no editan un video ya hecho: el texto es un prompt completo, escrito desde cero, para todo el video. Va **en inglés a propósito**, porque esas herramientas siguen mejor un prompt en inglés. El resto del informe sigue en español: el análisis, «Cambios vs. tu prompt», los avisos y las etiquetas. El prompt empieza por **Variants:**, que funciona como las variables del prompt: solo variantes reales de la ficha (`sale_props` o etiquetas del usuario), nunca fotos de galería, nombres de archivo, URLs ni hashes. Cada variante lleva caja, correa, esfera, índices, agujas, números y logotipo leídos de su foto. Si hay clave, esa lectura se cachea en `variant_descriptions.json` dentro de la galería; si no, se estiman los colores con los píxeles. Después van Scene, Shot sequence con tiempos, Requirements y Style. Fuera del bloque Variants, cada reloj se nombra solo como `Variant N (nombre)`, y cada toma dice qué variante hay en pantalla. No dice qué tramo conservar ni qué tramo cortar. Otras reglas: menos de 4000 caracteres, sin `9:16` y sin etiquetas `@`. Si la respuesta trae lenguaje de edición, no empieza por Variants, o sale mayormente en español, Marco la rechaza o la repara. Si falta la clave o la llamada falla, se muestra la plantilla, con la misma estructura, y un aviso con la causa exacta (clave ausente, HTTP, timeout o JSON ilegible). En las notas del prompt, un instante se escribe «at 0:01.9» y los hallazgos seguidos de la misma variante se juntan.

Si falta una clave o un juez falla, el otro juez y la revisión local siguen. El informe muestra un aviso en español. Sin ninguna clave, no se inventa el dictamen de los jueces.

```mermaid
flowchart TD
  A[Video cargado] --> B[Análisis local: movimiento, OCR, audio]
  B --> C{Hay fotos de la ficha?}
  C -->|No| H[Informe y plantilla]
  C -->|Sí| D[Barrido denso ~10 fps]
  D --> E[Revisión local de la esfera contra el SKU]
  D --> F[Juez principal claude-opus-5-6]
  D --> G[Segundo juez gpt-5.4]
  E --> I{Alguno marca el cuadro?}
  F --> I
  G --> I
  I -->|Sí| J[Hallazgo de producto y piso de riesgo]
  I -->|No| H
  J --> H
  H --> K{Hay OPENAI_API_KEY?}
  K -->|Sí| L[Análisis y prompt corregido]
  K -->|No| M[Plantilla y aviso]
  L --> N[Informe final]
  M --> N
```

### Registro de avisos (Fase 0)

```bash
.venv/bin/python backend/scripts/registrar_casos_tiktok.py
```

El script legado `run_marco21.py` (proxy OpenCV) queda solo como archivo histórico; no lo uses para investigación IA.

## Modelos recomendados

En el caso real de TikTok, un CURREN 8321 plateado con esfera negra se deforma entre 1.6 s y 2.0 s. Sobre 6 corridas:

| Modelo | Completo correcto | Atrapó el cuadro de evidencia | Falsos positivos en el cuadro limpio |
| --- | --- | --- | --- |
| claude-opus-5-6 | 5/6 | 5/6 | 0/6 |
| gpt-5.4 | 4/6 | 6/6 | 2/6 |
| gpt-6.1-terra | no atrapó el cuadro | 0 | — |
| gpt-4o | no atrapó el cuadro | 0 | — |
| claude-sonnet-4-5 / 4-6 | no atrapó el cuadro | 0 | — |

`claude-opus-5-6` atrapó la deformación al leer letras rotas, como «CUKREN», y números deformes. Necesita un `max_tokens` alto, cerca de 8000: con 1500 su razonamiento interno cortaba el JSON.

OpenAI apaga `gpt-4o` el 14 de enero de 2027. No lo dejes como modelo de visión.

Por defecto:

- Juez principal de la ficha: `MARCO_PRODUCT_JUDGE_PRIMARY=claude-opus-5-6`
- Segundo juez: `MARCO_PRODUCT_JUDGE_SECONDARY=gpt-5.4`
- Prompt corregido: `MARCO_PROMPT_MODEL=gpt-5.4`. Si no está definido, Marco usa `gpt-5.4` y no hereda `OPENAI_VISION_MODEL`.
- Módulo de video con `AI_PROVIDER=both`: `OPENAI_VISION_MODEL=gpt-5.4` y `CLAUDE_VISION_MODEL=claude-opus-5-6`

Un valor explícito en `.env` pisa el valor por defecto.

## Variables de entorno

| Variable | Valor por defecto | Para qué sirve |
| --- | --- | --- |
| `APP_HOST` | `127.0.0.1` | Dirección donde escucha el servidor. |
| `APP_PORT` | `8000` | Puerto del servidor. |
| `DATA_DIR` | `./data` | Videos, análisis y base local. |
| `MAX_UPLOAD_MB` | `400` | Tamaño máximo del video. |
| `MAX_DURATION_S` | `300` | Duración máxima del video. |
| `APP_TOKEN` | vacío | Si está definido, la API pide `Authorization: Bearer`. |
| `AI_PROVIDER` | `none` | `none`, `openai` o `both`. El comentario de secuencia no sale del equipo hasta activarlo y el interruptor de Ajustes. |
| `OPENAI_API_KEY` | vacío | Clave de OpenAI. Solo la lee el backend. |
| `OPENAI_VISION_MODEL` | `gpt-5.4` | Modelo de OpenAI para el módulo de video y, si no hay otro, respaldo de otros pasos. |
| `ANTHROPIC_API_KEY` | vacío | Clave de Anthropic para el juez principal y para Claude. |
| `CLAUDE_VISION_MODEL` | `claude-opus-5-6` | Modelo de Claude del módulo de video. Las llamadas usan `max_tokens` 8000. |
| `MARCO_PRODUCT_JUDGE_PRIMARY` | `claude-opus-5-6` | Juez principal de la ficha. |
| `MARCO_PRODUCT_JUDGE_SECONDARY` | `gpt-5.4` | Segundo juez de la ficha. |
| `MARCO_PRODUCT_VISION_MODEL` | vacío | Alias antiguo del segundo juez. Se usa solo si no está `MARCO_PRODUCT_JUDGE_SECONDARY`. |
| `MARCO_PROMPT_MODEL` | `gpt-5.4` | Modelo del análisis del informe y del prompt corregido. |
| `WHISPER_PROVIDER` | `none` | `none`, `faster_whisper` u `openai`. |
| `WHISPER_MODEL` | `small` | Modelo local de transcripción. |
| `OPENAI_TRANSCRIBE_MODEL` | `whisper-1` | Modelo de transcripción si el proveedor es OpenAI. |
| `TESSERACT_LANG` | `spa+eng` | Idiomas del OCR. |
| `FRONTEND_DIST` | `./frontend/dist` | Interfaz ya construida que sirve el backend. |

## Proveedor de IA

Por defecto el comentario de secuencia sale de las métricas de OpenCV. El doble juez de la ficha sí usa las claves si están en `.env`, porque sin ellas no hay lectura letra por letra del logotipo.

Para el módulo de video:

1. En `.env`, `AI_PROVIDER=openai` o `both`, con las claves correspondientes.
2. Reinicia el servidor.
3. En Ajustes, activa «Permitir enviar fotogramas».
4. El informe dirá cuántos JPEG se enviaron. Son fotogramas sueltos, no el video continuo.

Transcripción:

- `WHISPER_PROVIDER=faster_whisper` usa un modelo local. Hay que instalar `faster-whisper`.
- `WHISPER_PROVIDER=openai` envía el audio a OpenAI y cobra por minuto. También exige el interruptor de transcripción externa.
- `none` deja la transcripción como no disponible.

No hay identificador de música. El informe lo dice y no inventa una pista.

## Problemas frecuentes

- **El informe dice que falta una clave.** El juez sin clave no corre. El otro juez y la revisión local siguen. Pon la clave en `.env` y reinicia.
- **Claude corta el JSON.** El juez principal y el módulo de video piden `max_tokens` 8000. Si cambias el modelo, no bajes ese tope.
- **La API rechaza `temperature` o `max_tokens`.** Marco reintenta sin `temperature` o cambia `max_tokens` por `max_completion_tokens`.
- **TikTok Shop no entrega las fotos.** Pega el enlace otra vez o sube una imagen de referencia de los relojes. Sin fotos no hay comparación de producto.
- **Tesseract no está.** Ejecuta `scripts/install_tesseract_local.sh` o instala `tesseract-ocr` con español e inglés.
- **El prompt corregido sale de plantilla.** Falta `OPENAI_API_KEY` o la llamada falló. El aviso del informe dice la causa exacta: clave ausente, timeout, HTTP del modelo o JSON ilegible. El interruptor de Ajustes y `AI_PROVIDER` no apagan este paso.

## Carpetas TRUE y FALSE

`TRUE/` y `FALSE/` son etiquetas asignadas en este equipo. No se tratan como una aprobación o un rechazo oficial de TikTok. Son 13 videos aceptados y 5 penalizados, todos por «Still Frame Content». Con 18 videos, un corte que los separe puede estar ajustado a este conjunto. El de la pose (0,09) está en el hueco que se midió aquí; si se recalcula sin el penalizado más cercano, ese video podría quedar del otro lado y solo lo sostendría el bucle. No uses esa cifra como umbral de sanción.

```bash
.venv/bin/python backend/scripts/evaluar_dataset.py
```

El script solo lee los videos. Escribe el inventario, las métricas, la matriz y la propuesta de umbrales en `evaluacion/`. No cambia los archivos originales ni los umbrales de Ajustes. La página TRUE / FALSE compara el detector actual con esa regla sombra.

## Informe de ejemplo

`ejemplos/informe_video_de_prueba.md` se obtuvo analizando `ejemplos/video_de_prueba_presentacion.mp4`. El video es una presentación sintética renderizada en este equipo el 22 de octubre de 2026. No es un anuncio de Seedance ni un caso de la cuenta. Para regenerarlo:

```bash
.venv/bin/python backend/scripts/ejemplo_informe.py
```

## Qué está implementado

- Carga de MP4, MOV y WebM, reproducción, duración, resolución, relación de aspecto, fps y pista de audio.
- Miniaturas y línea de tiempo. El original no se reescribe.
- Detector de foto sostenida, fotograma congelado, variación casi nula, zoom digital, bucle, pantalla negra, pantalla final y presentación de fotos separada de un corte con movimiento real.
- Presentador en local: rostro con YuNet (OpenCV DNN) y manos y pose con MediaPipe. Los modelos están en `backend/app/models/`. No hace falta una clave.
- Fotograma fijo por movimiento: una homografía que explica toda la foto (paneo, zoom, temblor) no cuenta como movimiento del reloj. Si el presentador no se mueve dentro del plano, ese patrón sube el riesgo. Si sí se mueve, la pantalla final y el bucle corto dejan de fijar el piso.
- Código QR (`cv2.QRCodeDetector`, solo si se decodifica; una esfera no cuenta), teléfono +52, WhatsApp, @usuario, dominio y «link en bio».
- Marca de agua en las esquinas: TikTok, CapCut, Douyin o Instagram, por OCR.
- Fórmulas visibles en el informe. Gravedad técnica, confianza del detector y riesgo estimado van aparte. El promedio de módulos no puede ocultar el hallazgo visual más grave.
- Historial con métricas, puntuación, versión del detector y resultado de moderación anotado a mano.
- Alerta de posible error de texto, separada de una afirmación comercial exacta.
- Capturas de los hallazgos, informe, historial, borrado y comparación entre una versión y la corregida.
- OCR con Tesseract si el binario está disponible. Las afirmaciones de agua, material, garantía, precio o superioridad se marcan para verificar, no como falsas.
- Silencio con FFmpeg. Un video sin voz no sube solo a riesgo alto.
- Salto de color en el centro del encuadre, dentro del módulo visual.
- Enlace opcional de la ficha: galería de TikTok Shop, comparación lado a lado, revisión local de la esfera y doble juez.
- Prompt original opcional, análisis del informe y prompt corregido en inglés para regenerar el video.
- Adaptadores reales para OpenAI visión y para transcripción, apagados hasta que se configuren.
- Fichas de política con URL y fecha de consulta. Ninguna se marca cumplida.
- Umbrales editables. Límite de tamaño y de duración.

## Qué queda pendiente

- Identificar la música de fondo. Hace falta una base de huellas con licencia.
- Instalar y descargar `faster-whisper` si quieres transcripción local. No viene en el `requirements.txt` por el tamaño del modelo.
- Lectura automática del Seller Center el día de la publicación. Las fichas tienen fecha y hay que volver a abrirlas.
- Autenticidad del producto. Que el diseño coincida con la ficha no demuestra que sea original.
- Reparar el video. Marco no lo edita.

## Despliegue privado

La aplicación no tiene cuentas de usuario. No la publiques en internet.

En un servidor propio:

```bash
docker build -t marco .
docker run --rm -p 127.0.0.1:8000:8000 -v marco-data:/data --env-file .env marco
```

El `-p 127.0.0.1:8000:8000` evita que el puerto quede abierto en la red. Para usarla desde otro equipo, entra por un túnel SSH:

```bash
ssh -L 8000:127.0.0.1:8000 usuario@servidor
```

Opcional: define `APP_TOKEN` en `.env` y el mismo valor en `VITE_APP_TOKEN` antes de `npm run build`. Es una cerradura local, no un sistema de cuentas.

Los videos quedan en el volumen `/data`. Bórralos desde Ajustes o eliminando el volumen. No se suben a un proveedor salvo los interruptores de visión o transcripción.

## Políticas que usa el informe

Las fichas viven en `backend/app/data/policies.json`. Las que tienen fecha de consulta se redactaron el 22 de octubre de 2026 a partir de estas páginas:

- Content Policy de TikTok Shop México, página fechada el 10 de agosto de 2026: https://seller-mx.tiktok.com/university/essay?knowledge_id=8289533054535425
- Product Listing Policy, página fechada el 14 de octubre de 2026: https://seller-mx.tiktok.com/university/essay?knowledge_id=8357469202794241
- Normas de integridad y autenticidad de TikTok, vigentes desde el 24 de septiembre de 2026: https://www.tiktok.com/community-guidelines/en/integrity-authenticity

Hay una ficha de Estados Unidos sobre fotogramas fijos que el informe marca como otro mercado. No se aplica como regla de México. El criterio de imágenes estáticas de esta cuenta está guardado como experiencia propia, no como cita oficial.

TikTok puede cambiar esas páginas. Antes de publicar, ábrelas otra vez.
