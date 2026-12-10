# Diagnóstico Marco 2.1 IA — causa raíz

## Causa raíz

1. **Truncamiento por `max_completion_tokens`/`max_tokens` = 1600**: ambos proveedores agotaron el tope (usage.completion_tokens=1600). El JSON quedó incompleto (cortado dentro de `hallazgos`).
2. **Parser antiguo**: `parse_json_object` fallaba con JSON truncado y guardaba solo `texto[:2000]` con `parse_error=true`, sin reparar.
3. **Normalizador**: al recibir solo `{parse_error, texto}`, `features.slideshow` y el resto quedaban `None`. El comparador trataba eso como “sin señal” → `solo_apr=[]`, `campos_comparados=0`.
4. **OpenAI (`gpt-6.1-terra`)**: además, `message.content` quedó vacío en disco (`texto=""`) pese a completion_tokens=1600. No hay respuesta textual recuperable offline para OpenAI en esta corrida (posible salida en reasoning/otro campo no persistido).
5. **Claude**: el texto truncado en `multimodal_raw.texto` **sí** contiene los booleanos del schema; con reparación offline se recuperan 18/18.

- OpenAI sin campos conocidos tras reproceso: **18/18**
- Claude con campos recuperados: **18/18**
- Fase 3 (fuente Claude): solo_pen=['camera_moving', 'repeated_frames_detected'], solo_apr=['person_moving'], insuficientes=0
- Fase 4: acuerdo=N/A, comparables=0

## Ejemplo OpenAI (no recuperable)

```json
{
  "recovered_raw": {
    "repair_mode": "unrecoverable_empty",
    "parse_error": true,
    "from": "none",
    "keys": [
      "parse_error",
      "repair_mode",
      "texto"
    ]
  },
  "coverage": {
    "known": 0,
    "unknown": 11,
    "total": 11,
    "coverage": 0.0
  },
  "original_features_slideshow": null
}
```

## Ejemplo Claude (recuperado)

```json
{
  "archivo": "28cde7bc28dd029accf010fffcb11a52.mp4",
  "recovered_raw": {
    "repair_mode": "truncated_repair",
    "parse_error": false,
    "from": "multimodal_raw.texto",
    "keys": [
      "caracteristicas_recurrentes",
      "confianza_global",
      "congelamientos_prolongados",
      "duracion_dinamica_s",
      "duracion_estaticos_total_s",
      "fondo_cambia",
      "fondo_estatico",
      "fotos_pantalla_completa",
      "hallazgos",
      "imagenes_repetidas",
      "interaccion_persona_producto",
      "loops",
      "movimiento_artificial",
      "movimiento_humano_nivel",
      "movimiento_producto_nivel",
      "movimiento_real",
      "persona_real",
      "persona_se_mueve",
      "presentacion_reloj",
      "producto_fisico",
      "producto_se_mueve",
      "proporcion_dinamica",
      "repair_mode",
      "segmentos_fotografia_count",
      "slideshow",
      "solo_movimiento_camara",
      "tipo_transiciones",
      "tramo_quieto_max_s",
      "transiciones_simulan_movimiento",
      "usa_fotografias",
      "zoom_artificial"
    ]
  },
  "fields": {
    "person_visible": "true",
    "person_moving": "true",
    "physical_product_visible": "true",
    "product_moving": "true",
    "person_interacting_with_product": "true",
    "camera_moving": "false",
    "background_moving": "true",
    "static_image_detected": "true",
    "slideshow_detected": "true",
    "repeated_frames_detected": "false",
    "screen_recording_detected": "true"
  },
  "visual_description": "Reloj deportivo marca CURREN con caja rectangular, múltiples variantes de color (azul, rojo, negro, blanco, naranja), mostrado en muñeca, sobre superficies reflectantes, en close-ups de detalles y en caja de presentación",
  "coverage": {
    "known": 11,
    "unknown": 0,
    "total": 11,
    "coverage": 1.0
  }
}
```

## Esquema normalizado

person_visible, person_moving, physical_product_visible, product_moving, person_interacting_with_product, camera_moving, background_moving, static_image_detected, slideshow_detected, repeated_frames_detected, screen_recording_detected

Cada campo: estado `true` | `false` | `unknown`. `null` ≠ `false`.

## Penalizados (Claude)

- `7684497442854718740` (CURREN 8106): slideshow=true, static=true, person=true, product=true, evidencia_suficiente=True
- `7687468644309208341` (CURREN 9068): slideshow=true, static=true, person=false, product=true, evidencia_suficiente=True
- `7688988842359049492` (CURREN 8427): slideshow=true, static=true, person=true, product=true, evidencia_suficiente=True
- `7694527491192540436` (CURREN 9079): slideshow=true, static=true, person=true, product=true, evidencia_suficiente=True
- `7696010953292303637` (CURREN 8445): slideshow=false, static=true, person=true, product=true, evidencia_suficiente=True
