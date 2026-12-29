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

Al pulsar **Analizar**, Marco corre el motor técnico local (OpenCV, FFmpeg, OCR). Si no pegas un enlace de producto ni subes fotos, el riesgo global sale de ese motor y el flujo queda igual que antes. Si pegas **un** enlace de la ficha, subes las fotos de tu publicación, o ambas, Marco deja marcar cuáles usar y compara cuadros repartidos a lo largo del video con la foto de la misma variante (color de caja y de esfera). Ningún score es una aprobación o una sanción de TikTok.

### Link del producto (opcional)

1. Carga el video.
2. Pega un solo enlace de la ficha, por ejemplo `https://www.relojescurrenmexico.com.mx/producto/curren-8321-dorado/` o un enlace corto de TikTok Shop como `https://vt.tiktok.com/…`.
3. Pulsa **Cargar fotos** (también se leen al salir del campo o al pegar). Quita con un clic las miniaturas que no correspondan. En TikTok Shop se leen la galería y las fotos de cada variante; el nombre de la variante aparece debajo de la miniatura.
4. También puedes subir las fotos exactas de tu ficha de TikTok Shop, junto al enlace o en lugar de él. Aparecen en la misma cuadrícula, con casillas.
5. Opcional: pega **Prompt con el que se generó el video**. Queda guardado en el informe.
6. Analiza. El informe muestra **Foto de referencia vs. Cuadro del video** con el segundo exacto. Cada cuadro se empareja con la variante del mismo color. Si subiste fotos, el informe indica que la comparación es contra esas fotos de la ficha.

Después del informe, si hay `OPENAI_API_KEY`, Marco llama al modelo del prompt corregido con el informe, las fotos de la ficha, los cuadros de desajuste y el prompt original. El modelo se elige así: `MARCO_PROMPT_MODEL`, si no está `OPENAI_VISION_MODEL`, y si tampoco está, `gpt-6.1-terra`. Devuelve un **Análisis**, un **Prompt corregido** (máximo 4000 caracteres, sin `9:16` y sin etiquetas `@`) y, si pegaste el original, **Cambios vs. tu prompt**. Sin clave o si la llamada falla, se muestra el prompt de plantilla y un aviso. El prompt corregido no aprueba el video.

La extracción se queda con la galería y las variantes de esa ficha. En TikTok Shop lee el JSON embebido de la página (`__MODERN_ROUTER_DATA__` o `__MODERN_SSR_DATA__`) y junta las fotos de galería con las de cada variante, sin repetir el mismo `uri`. Si ese JSON no se puede leer, usa la extracción genérica de la página. Descarta logotipos, banners, iconos, miniaturas de otros productos y duplicados jpg/webp o de tamaño.

Para detectar un desajuste de diseño hace falta `OPENAI_API_KEY` en `.env`. La comparación usa `gpt-6.1-terra` por defecto (`MARCO_PRODUCT_VISION_MODEL` o, si no está, `OPENAI_VISION_MODEL`). El modelo revisa detalles finos de la variante emparejada: números e índices, anillo interior, logotipo, agujas, colores y, solo si aparecen, subesferas o ventana de fecha. Cada cuadro va con un recorte ampliado del producto. Sin clave, Marco no inventa una coincidencia: deja la comparación lado a lado y un aviso claro, y el riesgo visual no cambia. Con clave y un desajuste real, el hallazgo nombra la variante, el segundo y qué difiere, el informe deja de mostrar 100/100 y el prompt de **Cómo corregirlo** indica qué tramo cortar o cómo rehacer el producto para que coincida con la ficha.

El laboratorio «2.1 exp» y la pestaña de fotos del reloj se quitaron de la aplicación. Los scripts offline de esa investigación siguen en `backend/scripts/` y no entran en el puntaje.

### Registro de avisos (Fase 0)

```bash
.venv/bin/python backend/scripts/registrar_casos_tiktok.py
```

El script legado `run_marco21.py` (proxy OpenCV) queda solo como archivo histórico; no lo uses para investigación IA.

## Proveedor de IA

Por defecto no se envía nada fuera del equipo. El comentario de secuencia sale de las métricas de OpenCV y lo dice en el informe.

Para usar un modelo multimodal:

1. En `.env`, `AI_PROVIDER=openai` y `OPENAI_API_KEY` con la clave. La clave solo la lee el backend.
2. Reinicia el servidor.
3. En Ajustes, activa «Permitir enviar fotogramas». Hasta ese interruptor, no se sube nada aunque la clave exista.
4. El informe dirá cuántos JPEG se enviaron. Son fotogramas sueltos con su segundo, no el video continuo.

OpenAI cobra por tokens de imagen según el modelo de `OPENAI_VISION_MODEL`. La comparación con la ficha usa `MARCO_PRODUCT_VISION_MODEL` (`gpt-6.1-terra` si no defines otra cosa). El prompt corregido usa `MARCO_PROMPT_MODEL`, luego `OPENAI_VISION_MODEL`, y si no hay ninguna, `gpt-6.1-terra`. Consulta el precio vigente antes de activarlo. Con el interruptor apagado el coste externo es cero.

Transcripción:

- `WHISPER_PROVIDER=faster_whisper` usa un modelo local. Hay que instalar el paquete `faster-whisper`. La primera ejecución descarga el modelo indicado en `WHISPER_MODEL`.
- `WHISPER_PROVIDER=openai` envía el audio a OpenAI y cobra por minuto. También exige el interruptor de transcripción externa en Ajustes.
- `none` deja la transcripción como no disponible. El silencio y la ausencia de pista sí se miden.

No hay identificador de música. El informe lo dice y no inventa una pista.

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
- Enlace opcional de la ficha: galería de fotos, comparación lado a lado y revisión de coincidencia del producto.
- Prompt original opcional, análisis del informe con el modelo de visión y prompt corregido para regenerar el video.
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
