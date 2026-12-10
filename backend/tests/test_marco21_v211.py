"""Pruebas obligatorias Marco 2.1.1-exp (sin red, sin umbrales de producción)."""

from __future__ import annotations

from app.marco21_v211 import (
    EXPERIMENTAL_VERSION_V211,
    count_fenomenos,
    hallazgo_to_segment,
    legacy_problematic_filter_count,
    merge_intervals,
    structured_from_raw,
    validate_response_coherence,
    validate_segment_coherence,
)
from app.penalty_cases import EXPERIMENTAL_VERSION
from app.version import DETECTOR_VERSION


def test_version_v211_does_not_touch_production():
    assert DETECTOR_VERSION == "2.0.0"
    assert EXPERIMENTAL_VERSION == "2.1.1-exp"
    assert EXPERIMENTAL_VERSION_V211 == "2.1.1-exp"


def test_1_narrativa_foto_con_slideshow_false():
    raw = {
        "slideshow": False,
        "usa_fotografias": False,
        "hallazgos": [
            {
                "timestamp_inicio": 0.0,
                "timestamp_fin": 2.0,
                "descripcion_visual": "Fotografía fija del reloj sobre fondo negro",
                "caracteristica": "Acercamiento",
                "evidencia": "Imagen fija sin cambio entre fotogramas",
                "nivel_confianza": 0.9,
            }
        ],
    }
    result = structured_from_raw(raw, duration_s=15.0)
    seg = result["segmentos"][0]
    assert seg["tipo_visual"] == "foto_estatica"
    codes = {i["codigo"] for i in result["inconsistencias_modelo"]}
    assert "narrativa_foto_vs_bool_slideshow_false" in codes
    # No silent correction of globals
    assert result["globals_legacy"]["slideshow"] is False


def test_2_narrativa_movimiento_con_producto_false():
    raw = {
        "producto_se_mueve": False,
        "hallazgos": [
            {
                "timestamp_inicio": 1.0,
                "timestamp_fin": 3.0,
                "descripcion_visual": "El reloj gira sobre su eje en la muñeca",
                "caracteristica": "Rotacion",
                "evidencia": "Rotación del producto visible entre frames",
            }
        ],
    }
    result = structured_from_raw(raw, duration_s=10.0)
    codes = {i["codigo"] for i in result["inconsistencias_modelo"]}
    assert "narrativa_movimiento_vs_bool_producto_false" in codes


def test_3_etiquetas_libres_cuentan_sin_vocabulario():
    hallazgos = [
        {
            "timestamp_inicio": 0.0,
            "timestamp_fin": 1.5,
            "descripcion_visual": "Fotografía de producto profesional",
            "caracteristica": "Acercamiento",  # libre; no está en vocabulario Fase2
            "evidencia": "Fotografía fija del reloj",
        },
        {
            "timestamp_inicio": 2.0,
            "timestamp_fin": 3.0,
            "descripcion_visual": "Corte y giro de cámara",
            "caracteristica": "Corte y giro",
        },
    ]
    assert legacy_problematic_filter_count(hallazgos) == 0
    result = structured_from_raw({"hallazgos": hallazgos}, duration_s=15.0)
    assert result["segmentos"][0]["tipo_visual"] == "foto_estatica"
    assert result["informe_fenomenos"]["conteos"]["fotografia_fija"]["n_segmentos"] == 1
    assert result["segmentos"][0]["caracteristica_original"] == "Acercamiento"


def test_4_segmentos_solapados_sin_doble_conteo():
    segments = [
        hallazgo_to_segment(
            {
                "timestamp_inicio": 0.0,
                "timestamp_fin": 4.0,
                "descripcion_visual": "Fotografía fija A",
                "caracteristica": "foto",
            }
        ),
        hallazgo_to_segment(
            {
                "timestamp_inicio": 2.0,
                "timestamp_fin": 6.0,
                "descripcion_visual": "Fotografía fija B",
                "caracteristica": "foto",
            }
        ),
    ]
    counts = count_fenomenos(segments, duration_s=15.0)
    # Unión [0,6] = 6s, no 4+4=8
    assert counts["fotografia_fija"]["n_segmentos"] == 2
    assert counts["fotografia_fija"]["duracion_s_union"] == 6.0
    assert merge_intervals([(0.0, 4.0), (2.0, 6.0)]) == [(0.0, 6.0)]


def test_5_movimiento_camara_sin_movimiento_producto():
    seg = hallazgo_to_segment(
        {
            "timestamp_inicio": 0.0,
            "timestamp_fin": 2.0,
            "descripcion_visual": "Acercamiento: el reloj ocupa más espacio en el encuadre",
            "caracteristica": "Acercamiento",
            "evidencia": "La esfera ocupa más espacio a 2 s que a 0 s",
            "relacion_still_frame": "No se confirma movimiento físico del reloj",
        },
        {"solo_movimiento_camara": True, "producto_se_mueve": False},
    )
    assert seg["movimiento_camara"] in {"leve", "medio", "alto"}
    assert seg["movimiento_producto"] == "ninguno"
    # No must invent product motion from framing
    fen = count_fenomenos([seg], duration_s=10.0)
    assert fen["movimiento_fisico_producto"]["n_segmentos"] == 0


def test_6_zoom_artificial_sobre_fotografia():
    seg = hallazgo_to_segment(
        {
            "timestamp_inicio": 0.0,
            "timestamp_fin": 1.5,
            "descripcion_visual": "Zoom digital sobre fotografía de catálogo del reloj",
            "caracteristica": "zoom_artificial",
            "evidencia": "Zoom sobre foto de producto",
        },
        {"zoom_artificial": True, "usa_fotografias": True},
    )
    assert seg["tipo_visual"] == "zoom_sobre_foto"
    issues = validate_segment_coherence(seg, {"zoom_artificial": True})
    # Coherent: no forced inconsistency if tipo matches
    assert not any(i["codigo"] == "narrativa_zoom_foto_vs_tipo" for i in issues)


def test_7_fotograma_congelado():
    seg = hallazgo_to_segment(
        {
            "timestamp_inicio": 5.0,
            "timestamp_fin": 8.0,
            "descripcion_visual": "Fotograma congelado del video durante tres segundos",
            "caracteristica": "freeze",
            "evidencia": "Mismo frame repetido",
        }
    )
    assert seg["tipo_visual"] == "video_congelado"
    fen = count_fenomenos([seg], duration_s=15.0)
    assert fen["congelamientos"]["n_segmentos"] == 1
    assert fen["congelamientos"]["duracion_s_union"] == 3.0


def test_8_plano_real_poco_movimiento():
    seg = hallazgo_to_segment(
        {
            "timestamp_inicio": 0.0,
            "timestamp_fin": 1.88,
            "descripcion_visual": "Plano real con poco movimiento; persona y reloj casi estáticos",
            "caracteristica": "plano_quieto",
            "evidencia": "Variación baja en el tramo quieto",
        },
        {
            "movimiento_humano_nivel": "bajo",
            "movimiento_producto_nivel": "ninguno",
            "persona_se_mueve": False,
            "producto_se_mueve": False,
            "solo_movimiento_camara": False,
        },
    )
    assert seg["tipo_visual"] in {"video_real", "indeterminado"}
    fen = count_fenomenos([seg], duration_s=15.0)
    assert fen["plano_real_poco_movimiento"]["n_segmentos"] == 1
    assert fen["fotografia_fija"]["n_segmentos"] == 0


def test_9_datos_nulos_o_contradictorios():
    raw = {
        "slideshow": None,
        "usa_fotografias": None,
        "producto_se_mueve": None,
        "hallazgos": [
            {
                # sin timestamps, sin descripción
                "caracteristica": None,
                "descripcion_visual": None,
                "evidencia": None,
            },
            {
                "timestamp_inicio": 3.0,
                "timestamp_fin": 1.0,  # inválido
                "descripcion_visual": "Reloj completamente inmóvil sobre mesa",
                "movimiento_producto": "alto",
                "evidencia": "Posición idéntica",
            },
        ],
    }
    # Explicit movimiento_producto alto with inmóvil narrative
    seg = hallazgo_to_segment(raw["hallazgos"][1], raw)
    # Force the contradictory field as if model declared it
    seg["movimiento_producto"] = "alto"
    issues = validate_segment_coherence(seg, raw)
    codes = {i["codigo"] for i in issues}
    assert "narrativa_inmovil_vs_movimiento_producto" in codes
    assert "timestamp_invalido" in codes

    empty = hallazgo_to_segment(raw["hallazgos"][0], raw)
    empty_issues = validate_segment_coherence(empty, raw)
    assert any(i["codigo"] == "datos_nulos" for i in empty_issues)

    result = structured_from_raw(raw, duration_s=10.0)
    assert result["informe_fenomenos"]["sancion_inferida"] is None
    assert result["informe_fenomenos"]["predice_moderacion_tiktok"] is False


def test_no_infraction_from_single_photo():
    raw = {
        "hallazgos": [
            {
                "timestamp_inicio": 0.0,
                "timestamp_fin": 1.0,
                "descripcion_visual": "Fotografía fija breve",
                "evidencia": "Una sola foto",
            },
            {
                "timestamp_inicio": 2.0,
                "timestamp_fin": 8.0,
                "descripcion_visual": "Persona real gira la muñeca; el reloj gira con la mano",
                "evidencia": "Movimiento físico del brazo y producto",
                "caracteristica": "interaccion",
            },
        ],
        "persona_se_mueve": True,
        "producto_se_mueve": True,
        "movimiento_real": True,
    }
    result = structured_from_raw(raw, duration_s=15.0)
    informe = result["informe_fenomenos"]
    assert informe["sancion_inferida"] is None
    assert any(f["fenomeno"] == "fotografia_fija" for f in informe["fenomenos_encontrados"])
    assert informe["hay_movimiento_fisico_producto_en_otros_segmentos"] is True
    photo = next(f for f in informe["fenomenos_encontrados"] if f["fenomeno"] == "fotografia_fija")
    assert photo["duracion_s"] == 1.0
    assert photo["proporcion_del_video"] == round(1.0 / 15.0, 4)


def test_validate_response_coherence_presentacion():
    issues = validate_response_coherence(
        {
            "presentacion_reloj": "Secuencia de fotografías de catálogo del reloj",
            "slideshow": False,
            "usa_fotografias": False,
            "hallazgos": [],
        }
    )
    assert any(i["codigo"] == "presentacion_foto_vs_bools_false" for i in issues)
