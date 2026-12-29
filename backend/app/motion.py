"""Medición de variación visual.

El archivo original no se modifica. Se leen fotogramas, se reducen y se
calculan métricas. Un corte de plano no se cuenta como movimiento interno.

Fórmulas
--------
Sea gris_i un fotograma en escala de grises con el lado mayor igual a
``analysis_max_side``. dt_i es el tiempo en segundos entre la muestra i-1 e i.

MAD_i = mean(|gris_i - gris_{i-1}|) / 255
    Diferencia absoluta media, en el rango [0, 1].

FLOW_i = mean(sqrt(fx^2 + fy^2)) / dt_i
    Velocidad media del flujo óptico de Farnebäck, en píxeles por segundo
    del fotograma reducido (no del video original).

HIST_i = correlación de histogramas de luminancia de 32 bins
    (cv2.HISTCMP_CORREL), en [-1, 1].

PEAK_i = max(media de magnitud de Farnebäck en cada celda de una rejilla 4×4) / dt_i.
    Así un reloj que se mueve no desaparece en el promedio del fotograma.

COLOR_i = correlación HSV del fotograma completo.

Corte de escena si MAD >= cut_mad, o COLOR <= cut_hist,
    o (HIST de luminancia <= cut_hist y MAD >= cut_mad_soft).
Un corte separa planos. No es movimiento de cámara ni del reloj.

Pantalla negra si mean(gris) <= black_luma, std(gris) <= black_std
    y el intervalo no es un corte.

Zoom digital si, al encoger el fotograma actual, la MAD del 70 % central
    baja respecto a la MAD cruda: escala >= 1.05, MAD cruda >= 0.008,
    MAD alineada + 0.004 < 0.70 × MAD cruda y MAD alineada <= 0.03.
    Un zoom muy lento, indistinguible de una foto, queda como congelado.

Congelado si MAD <= frozen_mad, PEAK <= frozen_flow_px_s
    y la fracción de píxeles con diferencia > 12 niveles es <= 0.012.
Casi estático si MAD <= static_mad, PEAK <= static_flow_px_s
    y esa fracción es <= 0.025.

Cambio de aspecto en el centro, para el módulo de producto:
    correlación HSV del recuadro central (lado ≈ 0.34 × lado menor) < aspect_hist_max,
    MAD del borde <= aspect_border_mad_max, PEAK <= aspect_flow_max
    y MAD del fotograma <= aspect_full_mad_max.
    No se afirma la causa.

Confianza de un tramo congelado o estático:
    0.5 * (1 - MAD / static_mad) + 0.5 * (1 - FLOW / static_flow_px_s)
    recortada a [0, 1]. Si ambos valores están muy por debajo del umbral,
    la confianza se acerca a 1. Si apenas cruzan el umbral, baja.

Confianza del detector:
    0.45 * min(1, fps_de_muestreo / 4)
    + 0.35 * acuerdo
    + 0.20 * 1 si se leyeron al menos dos fotogramas
El acuerdo es 1 cuando no hay intervalos estáticos. Si los hay, es la
fracción en la que MAD y FLOW están los dos por debajo del umbral estático.

Suma visual, de 0 a 100, solo con tramos que superan slideshow_min_hold_s
(los parpadeos más cortos no suman):

    hold = min(duración_máxima / sat_hold_s, 1) * w_hold
    ratio = min((segundos_de_baja_variación / duración) / sat_ratio, 1) * w_ratio
    slides = w_slideshow si hay patrón de presentación, si no 0
    zoom = min(segundos_de_zoom / sat_zoom_s, 1) * w_zoom
    black = min(segundos_en_negro / sat_black_s, 1) * w_black
    loop = w_loop si hay un bucle con movimiento interno, si no 0

Gravedad técnica de un tramo = min(100, duración_del_tramo / sat_hold_s × 100).
El riesgo visual mostrado es max(suma, gravedad técnica máxima). La categoría
no usa ese máximo: así un tramo corto no desaparece en el promedio y tampoco
se convierte en infracción solo por cruzar un número.

Patrón de presentación: al menos slideshow_min_count tramos congelados,
estáticos o de zoom, cada uno de al menos slideshow_min_hold_s.

Categoría visual, calculada con la suma y no con la gravedad técnica:
    RIESGO ALTO si el patrón de presentación es verdadero,
        o la duración máxima de baja variación >= high_hold_s,
        o la suma >= 55.
    REVISAR si la suma >= 25 o hay un hallazgo de severidad revisar o alto.
    SIN ALERTAS IMPORTANTES en otro caso.

Un plano fijo por debajo de min_finding_s no genera hallazgo individual.
Ninguna duración demuestra por sí sola una sanción.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from app.config import default_thresholds


class VideoError(Exception):
    """El archivo no se puede decodificar o no aporta fotogramas útiles."""


LOW_VARIATION = ("frozen", "static", "zoom", "black")


@dataclass
class FrameSample:
    t: float
    gray: np.ndarray
    luma_mean: float
    luma_std: float
    gray_hist: np.ndarray
    color_hist: np.ndarray
    center_hist: np.ndarray


@dataclass
class Interval:
    start_s: float
    end_s: float
    mad: float
    flow_px_s: float
    hist_corr: float
    luma_mean: float
    luma_std: float
    zoom_per_s: float
    residual_ratio: float
    center_hist_corr: float
    border_mad: float
    color_corr: float
    change_fraction: float
    peak_flow_px_s: float
    zoom_scale: float
    zoom_raw_mad: float
    zoom_aligned_mad: float
    label: str = "motion"
    aspect_change: bool = False

    @property
    def duration(self) -> float:
        return max(0.0, self.end_s - self.start_s)


@dataclass
class Segment:
    start_s: float
    end_s: float
    label: str
    mad: float
    flow_px_s: float
    hist_corr: float
    zoom_per_s: float
    residual_ratio: float
    luma_mean: float
    peak_flow_px_s: float
    change_fraction: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end_s - self.start_s)


def _resize_max(frame: np.ndarray, max_side: int) -> np.ndarray:
    height, width = frame.shape[:2]
    longest = max(height, width)
    if longest <= max_side:
        return frame
    scale = max_side / float(longest)
    size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    return cv2.resize(frame, size, interpolation=cv2.INTER_AREA)


def _gray_hist(gray: np.ndarray) -> np.ndarray:
    hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
    cv2.normalize(hist, hist)
    return hist


def _color_hist(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _center_hist(bgr: np.ndarray) -> np.ndarray:
    """Histograma del recuadro central, del tamaño de un primer plano de reloj."""
    height, width = bgr.shape[:2]
    side = max(8, int(round(0.34 * min(height, width))))
    cy, cx = height // 2, width // 2
    y0, x0 = max(0, cy - side // 2), max(0, cx - side // 2)
    crop = bgr[y0 : y0 + side, x0 : x0 + side]
    if crop.size == 0:
        crop = bgr
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [18, 8], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _border_mad(prev_gray: np.ndarray, gray: np.ndarray) -> float:
    height = prev_gray.shape[0]
    band = max(1, int(height * 0.12))
    top = cv2.absdiff(prev_gray[:band], gray[:band])
    bottom = cv2.absdiff(prev_gray[-band:], gray[-band:])
    return float(top.mean() + bottom.mean()) / 2.0 / 255.0


def _peak_flow(flow: np.ndarray) -> float:
    """Mayor flujo medio entre 16 celdas. Así un reloj que se mueve no se diluye en el fondo."""
    magnitude = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
    height, width = magnitude.shape
    peaks: list[float] = []
    for gy in range(4):
        for gx in range(4):
            y0, y1 = int(height * gy / 4), int(height * (gy + 1) / 4)
            x0, x1 = int(width * gx / 4), int(width * (gx + 1) / 4)
            cell = magnitude[y0:y1, x0:x1]
            if cell.size:
                peaks.append(float(cell.mean()))
    return max(peaks) if peaks else 0.0


def _zoom_match(prev_gray: np.ndarray, cur_gray: np.ndarray) -> tuple[float, float, float]:
    """Comprueba si encoger el fotograma actual lo alinea con el anterior.

    Devuelve (escala, MAD_cruda, MAD_alineada), ambas MAD en [0, 1], medidas
    en el 70 % central para ignorar el borde replicado por un zoom digital.
    """
    height, width = prev_gray.shape[:2]

    def central(image: np.ndarray, frac: float = 0.70) -> np.ndarray:
        h, w = image.shape[:2]
        y0, y1 = int(h * (1 - frac) / 2), int(h * (1 + frac) / 2)
        x0, x1 = int(w * (1 - frac) / 2), int(w * (1 + frac) / 2)
        return image[y0:y1, x0:x1]

    raw = float(cv2.absdiff(central(prev_gray), central(cur_gray)).mean()) / 255.0
    best_scale = 1.0
    best = raw
    for scale in (1.06, 1.12, 1.20, 1.30, 1.45):
        shrunk_w = max(8, int(round(width / scale)))
        shrunk_h = max(8, int(round(height / scale)))
        shrunk = cv2.resize(cur_gray, (shrunk_w, shrunk_h), interpolation=cv2.INTER_AREA)
        y0 = max(0, (height - shrunk_h) // 2)
        x0 = max(0, (width - shrunk_w) // 2)
        window = prev_gray[y0 : y0 + shrunk_h, x0 : x0 + shrunk_w]
        if window.shape != shrunk.shape:
            continue
        aligned = float(cv2.absdiff(central(window), central(shrunk)).mean()) / 255.0
        if aligned < best:
            best = aligned
            best_scale = scale
    return best_scale, raw, best


def _radial_zoom(flow: np.ndarray, dt: float) -> tuple[float, float]:
    height, width = flow.shape[:2]
    step = max(1, int(max(height, width) / 80))
    ys, xs = np.mgrid[0:height:step, 0:width:step]
    fx = flow[::step, ::step, 0]
    fy = flow[::step, ::step, 1]
    cx = (width - 1) / 2.0
    cy = (height - 1) / 2.0
    x = xs.astype(np.float32) - cx
    y = ys.astype(np.float32) - cy
    denom = float(np.sum(x * x + y * y)) + 1e-6
    scale = float(np.sum(fx * x + fy * y) / denom)
    residual = np.abs(fx - scale * x) + np.abs(fy - scale * y)
    magnitude = np.sqrt(fx * fx + fy * fy)
    ratio = float(residual.mean() / (magnitude.mean() + 1e-6))
    per_s = abs(scale) / max(dt, 1e-3)
    return per_s, ratio


def _ahash(gray: np.ndarray) -> np.ndarray:
    small = cv2.resize(gray, (8, 8), interpolation=cv2.INTER_AREA)
    return (small > float(small.mean())).astype(np.uint8).ravel()


def sample_video(path: str, settings: dict) -> tuple[list[FrameSample], float]:
    capture = cv2.VideoCapture(path)
    if not capture.isOpened():
        raise VideoError(
            "OpenCV no pudo abrir el video. El códec o el contenedor no son compatibles con el decodificador disponible."
        )
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
    if fps <= 1e-3:
        fps = 30.0
    duration = frame_count / fps if frame_count > 0 else 0.0
    target = float(settings["sample_fps"])
    if duration > 90:
        target = min(target, max(2.0, 700.0 / duration))
    step = max(1, int(round(fps / target)))
    max_side = int(settings["analysis_max_side"])
    samples: list[FrameSample] = []
    index = 0
    ok_frames = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        ok_frames += 1
        take = index % step == 0
        index += 1
        if not take:
            continue
        if frame is None or frame.size == 0:
            continue
        small = _resize_max(frame, max_side)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        samples.append(
            FrameSample(
                t=(index - 1) / fps,
                gray=gray,
                luma_mean=float(gray.mean()),
                luma_std=float(gray.std()),
                gray_hist=_gray_hist(gray),
                color_hist=_color_hist(small),
                center_hist=_center_hist(small),
            )
        )
    capture.release()
    if ok_frames < 2 or len(samples) < 2:
        raise VideoError(
            "Se abrió el archivo, pero no hay suficientes fotogramas decodificados. "
            "Puede estar corrupto o usar un códec que este OpenCV no lee."
        )
    if duration <= 0 and samples:
        duration = samples[-1].t
    return samples, float(duration)


def _metrics(prev: FrameSample, cur: FrameSample) -> Interval:
    dt = max(1e-3, cur.t - prev.t)
    diff = cv2.absdiff(prev.gray, cur.gray)
    mad = float(diff.mean()) / 255.0
    change_fraction = float((diff > 12).mean())
    hist_corr = float(cv2.compareHist(prev.gray_hist, cur.gray_hist, cv2.HISTCMP_CORREL))
    color_corr = float(cv2.compareHist(prev.color_hist, cur.color_hist, cv2.HISTCMP_CORREL))
    center_corr = float(cv2.compareHist(prev.center_hist, cur.center_hist, cv2.HISTCMP_CORREL))
    border = _border_mad(prev.gray, cur.gray)
    flow_px_s = 0.0
    peak_flow_px_s = 0.0
    zoom_per_s = 0.0
    residual_ratio = 1.0
    if mad < 0.45:
        flow = cv2.calcOpticalFlowFarneback(prev.gray, cur.gray, None, 0.5, 3, 15, 3, 5, 1.2, 0)
        magnitude = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
        flow_px_s = float(magnitude.mean()) / dt
        peak_flow_px_s = _peak_flow(flow) / dt
        zoom_per_s, residual_ratio = _radial_zoom(flow, dt)
    zoom_scale, zoom_raw, zoom_aligned = _zoom_match(prev.gray, cur.gray)
    return Interval(
        start_s=prev.t,
        end_s=cur.t,
        mad=mad,
        flow_px_s=flow_px_s,
        hist_corr=hist_corr,
        luma_mean=cur.luma_mean,
        luma_std=cur.luma_std,
        zoom_per_s=zoom_per_s,
        residual_ratio=residual_ratio,
        center_hist_corr=center_corr,
        border_mad=border,
        color_corr=color_corr,
        change_fraction=change_fraction,
        peak_flow_px_s=peak_flow_px_s,
        zoom_scale=zoom_scale,
        zoom_raw_mad=zoom_raw,
        zoom_aligned_mad=zoom_aligned,
    )


def _is_cut(interval: Interval, settings: dict) -> bool:
    if interval.mad >= float(settings["cut_mad"]):
        return True
    # Un cambio de plano puede conservar la luminancia y cambiar el color.
    if interval.color_corr <= float(settings["cut_hist"]):
        return True
    return interval.hist_corr <= float(settings["cut_hist"]) and interval.mad >= float(settings["cut_mad_soft"])


def _is_zoom(interval: Interval) -> bool:
    """El acercamiento explica el cambio mejor que un objeto que se desplaza."""
    if interval.zoom_scale < 1.05:
        return False
    if interval.zoom_raw_mad < 0.008:
        return False
    return interval.zoom_aligned_mad + 0.004 < interval.zoom_raw_mad * 0.70 and interval.zoom_aligned_mad <= 0.03


def label_intervals(samples: list[FrameSample], settings: dict) -> list[Interval]:
    intervals = [_metrics(samples[i - 1], samples[i]) for i in range(1, len(samples))]
    for interval in intervals:
        if _is_cut(interval, settings):
            interval.label = "cut"
            continue
        black = (
            interval.luma_mean <= float(settings["black_luma"])
            and interval.luma_std <= float(settings["black_std"])
        )
        if black:
            interval.label = "black"
            continue
        if _is_zoom(interval):
            interval.label = "zoom"
        elif (
            interval.mad <= float(settings["frozen_mad"])
            and interval.peak_flow_px_s <= float(settings["frozen_flow_px_s"])
            and interval.change_fraction <= 0.012
        ):
            interval.label = "frozen"
        elif (
            interval.mad <= float(settings["static_mad"])
            and interval.peak_flow_px_s <= float(settings["static_flow_px_s"])
            and interval.change_fraction <= 0.025
        ):
            interval.label = "static"
        else:
            interval.label = "motion"
        interval.aspect_change = (
            interval.center_hist_corr < float(settings["aspect_hist_max"])
            and interval.border_mad <= float(settings["aspect_border_mad_max"])
            and interval.peak_flow_px_s <= float(settings["aspect_flow_max"])
            and interval.mad <= float(settings["aspect_full_mad_max"])
        )
    _absorb_blips(intervals, settings)
    return intervals


def _absorb_blips(intervals: list[Interval], settings: dict) -> None:
    """Un fotograma ruidoso entre dos tramos quietos no rompe el tramo.

    No atraviesa cortes. Así un cambio de plano sigue siendo un cambio de plano.
    """
    labels = [item.label for item in intervals]
    limit = float(settings["blip_mad"])
    for index in range(1, len(intervals) - 1):
        if labels[index] == "cut" or labels[index - 1] != labels[index + 1]:
            continue
        if labels[index - 1] not in LOW_VARIATION:
            continue
        if intervals[index].mad <= limit:
            labels[index] = labels[index - 1]
            intervals[index].label = labels[index]


def group_segments(intervals: list[Interval], duration: float) -> list[Segment]:
    if not intervals:
        return []
    groups: list[list[Interval]] = [[intervals[0]]]
    for interval in intervals[1:]:
        if interval.label == groups[-1][-1].label:
            groups[-1].append(interval)
        else:
            groups.append([interval])
    segments: list[Segment] = []
    for group in groups:
        segments.append(
            Segment(
                start_s=group[0].start_s,
                end_s=group[-1].end_s,
                label=group[0].label,
                mad=float(np.mean([item.mad for item in group])),
                flow_px_s=float(np.mean([item.flow_px_s for item in group])),
                hist_corr=float(np.mean([item.hist_corr for item in group])),
                zoom_per_s=float(np.mean([item.zoom_per_s for item in group])),
                residual_ratio=float(np.mean([item.residual_ratio for item in group])),
                luma_mean=float(np.mean([item.luma_mean for item in group])),
                peak_flow_px_s=float(np.mean([item.peak_flow_px_s for item in group])),
                change_fraction=float(np.mean([item.change_fraction for item in group])),
            )
        )
    tail = duration - segments[-1].end_s
    step = intervals[-1].duration if intervals else 0.0
    if 0 < tail <= max(step, 0.05) * 1.6:
        segments[-1].end_s = duration
    return segments


def detect_loop(samples: list[FrameSample], intervals: list[Interval], settings: dict) -> dict | None:
    if len(samples) < 8:
        return None
    hashes = [_ahash(sample.gray) for sample in samples]
    count = len(hashes)
    dt = max(1e-3, samples[1].t - samples[0].t)
    min_period = max(3, int(round(0.6 / dt)))
    ham_max = int(settings["loop_hamming_max"])
    best: dict | None = None
    for period in range(min_period, count // 2 + 1):
        distances = [int(np.count_nonzero(hashes[i] != hashes[i + period])) for i in range(count - period)]
        run_start = None
        run_len = 0
        best_run = (0, 0)
        for index, distance in enumerate(distances):
            if distance <= ham_max:
                if run_start is None:
                    run_start = index
                    run_len = 1
                else:
                    run_len += 1
                if run_len > best_run[1]:
                    best_run = (run_start, run_len)
            else:
                run_start = None
                run_len = 0
        start_index, length = best_run
        if length < period:
            continue
        window_intervals = intervals[start_index : min(start_index + period, len(intervals))]
        moving = [
            item
            for item in window_intervals
            if item.label == "motion" or item.change_fraction >= 0.018 or item.peak_flow_px_s >= float(settings["static_flow_px_s"])
        ]
        if len(moving) < max(1, len(window_intervals) // 2):
            continue
        end_index = min(count - 1, start_index + length)
        window = distances[start_index : start_index + length]
        if float(np.mean(window)) > 2.0:
            continue
        candidate = {
            "start_s": samples[start_index].t,
            "end_s": samples[end_index].t,
            "period_s": period * dt,
            "mean_hamming": float(np.mean(window)),
        }
        if best is None or (candidate["end_s"] - candidate["start_s"]) > (best["end_s"] - best["start_s"]):
            best = candidate
    return best


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def hold_confidence(mad: float, flow: float, settings: dict) -> float:
    mad_part = _clamp(1.0 - mad / max(float(settings["static_mad"]), 1e-6))
    flow_part = _clamp(1.0 - flow / max(float(settings["static_flow_px_s"]), 1e-6))
    return round(0.5 * mad_part + 0.5 * flow_part, 3)


def detector_confidence(samples: list[FrameSample], intervals: list[Interval], settings: dict) -> tuple[float, str]:
    if len(samples) < 2:
        return 0.0, "No hay suficientes fotogramas para estimar la confianza."
    span = max(1e-3, samples[-1].t - samples[0].t)
    sample_fps = (len(samples) - 1) / span
    sampling_q = _clamp(sample_fps / 4.0)
    static_intervals = [item for item in intervals if item.label in ("frozen", "static")]
    if not static_intervals:
        agreement = 1.0
    else:
        hits = 0
        for item in static_intervals:
            if item.mad <= float(settings["static_mad"]) and item.flow_px_s <= float(settings["static_flow_px_s"]):
                hits += 1
        agreement = hits / len(static_intervals)
    confidence = 0.45 * sampling_q + 0.35 * agreement + 0.20
    formula = (
        "0.45 × min(1, fps_de_muestreo / 4) + 0.35 × acuerdo_MAD_y_flujo + 0.20 × decodificación. "
        f"fps_de_muestreo={sample_fps:.2f}, acuerdo={agreement:.2f}."
    )
    return round(confidence, 3), formula


def _counted(segments: list[Segment], settings: dict) -> list[Segment]:
    minimum = float(settings["slideshow_min_hold_s"])
    return [segment for segment in segments if segment.label in LOW_VARIATION and segment.duration >= minimum]


def visual_score(duration: float, segments: list[Segment], slideshow: bool, loop: bool, settings: dict) -> tuple[float, dict]:
    counted = _counted(segments, settings)
    longest = max((segment.duration for segment in counted), default=0.0)
    low_s = sum(segment.duration for segment in counted)
    zoom_s = sum(segment.duration for segment in counted if segment.label == "zoom")
    black_s = sum(segment.duration for segment in counted if segment.label == "black")
    ratio = low_s / duration if duration > 0 else 0.0
    components = {
        "hold": min(longest / float(settings["sat_hold_s"]), 1.0) * float(settings["w_hold"]),
        "ratio": min(ratio / float(settings["sat_ratio"]), 1.0) * float(settings["w_ratio"]) if duration else 0.0,
        "slideshow": float(settings["w_slideshow"]) if slideshow else 0.0,
        "zoom": min(zoom_s / float(settings["sat_zoom_s"]), 1.0) * float(settings["w_zoom"]),
        "black": min(black_s / float(settings["sat_black_s"]), 1.0) * float(settings["w_black"]),
        "loop": float(settings["w_loop"]) if loop else 0.0,
    }
    score = min(100.0, sum(components.values()))
    return round(score, 2), {key: round(value, 2) for key, value in components.items()}


def score_formula(settings: dict) -> str:
    return (
        "riesgo_visual = min(100, "
        f"min(duración_máxima/{settings['sat_hold_s']}, 1)×{settings['w_hold']} + "
        f"min((segundos_baja_variación/duración)/{settings['sat_ratio']}, 1)×{settings['w_ratio']} + "
        f"{settings['w_slideshow']} si hay presentación de fotografías + "
        f"min(segundos_zoom/{settings['sat_zoom_s']}, 1)×{settings['w_zoom']} + "
        f"min(segundos_negro/{settings['sat_black_s']}, 1)×{settings['w_black']} + "
        f"{settings['w_loop']} si hay bucle). "
        f"Solo entran tramos de baja variación de al menos {settings['slideshow_min_hold_s']} s. "
        "El riesgo visual mostrado es el máximo entre esa suma y la gravedad técnica del hallazgo visual más alto "
        "(min(100, duración del tramo / sat_hold_s × 100)). "
        f"La categoría usa la suma, no ese máximo: RIESGO ALTO si hay presentación, "
        f"o la duración máxima ≥ {settings['high_hold_s']} s, o la suma ≥ 55. "
        "Una duración concreta no demuestra una sanción."
    )


def _slideshow(segments: list[Segment], settings: dict) -> bool:
    holds = [
        segment
        for segment in segments
        if segment.label in ("frozen", "static", "zoom") and segment.duration >= float(settings["slideshow_min_hold_s"])
    ]
    return len(holds) >= int(settings["slideshow_min_count"])


def _aspect_segments(intervals: list[Interval]) -> list[tuple[float, float, float]]:
    groups: list[list[Interval]] = []
    for interval in intervals:
        if not interval.aspect_change:
            continue
        if groups and abs(interval.start_s - groups[-1][-1].end_s) < 1e-6:
            groups[-1].append(interval)
        else:
            groups.append([interval])
    found = []
    for group in groups:
        corr = float(np.mean([item.center_hist_corr for item in group]))
        found.append((group[0].start_s, group[-1].end_s, corr))
    return found


CONFIDENCE_BASIS = (
    "0.5 × (1 − MAD / umbral_MAD_estático) + 0.5 × (1 − flujo / umbral_flujo_estático), recortado a [0, 1]."
)
MAD_FORMULA = "MAD = mean(|gris_i − gris_anterior|) / 255, sobre el fotograma reducido."
FLOW_FORMULA = "flujo_px_s = mean(magnitud del flujo de Farnebäck) / dt, en el fotograma reducido."
SEVERITY_BASIS = (
    "min(100, duración del tramo / sat_hold_s × 100). "
    "Mide ese tramo y no el promedio del video. No es una probabilidad de sanción."
)
CAVEAT = (
    " Esta duración no demuestra por sí sola una sanción. "
    "El umbral está en Ajustes y el hallazgo conserva su métrica."
)


def _technical_severity(duration: float, settings: dict) -> float:
    span = max(float(settings["sat_hold_s"]), 1e-6)
    return round(min(100.0, float(duration) / span * 100.0), 2)


def _finding(
    finding_type: str,
    severity: str,
    start_s: float,
    end_s: float,
    title: str,
    reason: str,
    recommendation: str,
    confidence: float,
    confidence_basis: str,
    metric_name: str,
    metric_value: float,
    metric_formula: str,
    metrics: dict,
    technical_severity: float = 0.0,
    technical_severity_basis: str = SEVERITY_BASIS,
) -> dict:
    return {
        "id": "",
        "module": "visual",
        "type": finding_type,
        "severity": severity,
        "start_s": round(start_s, 3),
        "end_s": round(end_s, 3),
        "title": title,
        "reason": reason,
        "recommendation": recommendation,
        "confidence": round(float(confidence), 3),
        "confidence_basis": confidence_basis,
        "metric_name": metric_name,
        "metric_value": round(float(metric_value), 4),
        "metric_formula": metric_formula,
        "metrics": {key: round(float(value), 4) for key, value in metrics.items()},
        "technical_severity": round(float(technical_severity), 2),
        "technical_severity_basis": technical_severity_basis,
        "evidence": [],
    }


def _loop_observation(loop: dict | None, settings: dict) -> dict | None:
    if loop is None:
        return None
    duration = float(loop["end_s"]) - float(loop["start_s"])
    minimum = float(settings["min_finding_s"])
    return {
        "start_s": round(float(loop["start_s"]), 3),
        "end_s": round(float(loop["end_s"]), 3),
        "duration_s": round(duration, 3),
        "period_s": round(float(loop["period_s"]), 3),
        "mean_hamming": round(float(loop["mean_hamming"]), 3),
        "entra_en_hallazgo": duration >= minimum,
        "motivo_si_no_entra": ""
        if duration >= minimum
        else f"La duración {duration:.3f} s es menor que min_finding_s ({minimum} s). El riesgo de producción no usa este intervalo como hallazgo.",
    }


def _severity_for_hold(duration: float, settings: dict) -> str:
    if duration >= float(settings["high_hold_s"]):
        return "alto"
    return "revisar"


def build_findings(
    segments: list[Segment],
    intervals: list[Interval],
    loop: dict | None,
    slideshow: bool,
    duration: float,
    settings: dict,
) -> list[dict]:
    findings: list[dict] = []
    minimum = float(settings["min_finding_s"])
    for segment in segments:
        if segment.label not in LOW_VARIATION or segment.duration < minimum:
            continue
        metrics = {
            "mad": segment.mad,
            "flow_px_s": segment.flow_px_s,
            "hist_corr": segment.hist_corr,
            "zoom_per_s": segment.zoom_per_s,
            "residual_ratio": segment.residual_ratio,
            "luma_mean": segment.luma_mean,
            "peak_flow_px_s": segment.peak_flow_px_s,
            "change_fraction": segment.change_fraction,
            "duration_s": segment.duration,
        }
        confidence = hold_confidence(segment.mad, segment.flow_px_s, settings)
        severity_value = _technical_severity(segment.duration, settings)
        end_card = segment.start_s >= duration * 0.72 and segment.duration < duration * 0.8
        if segment.label == "black":
            findings.append(
                _finding(
                    "black",
                    _severity_for_hold(segment.duration, settings),
                    segment.start_s,
                    segment.end_s,
                    "Pantalla negra o vacía",
                    f"La luminancia media es {segment.luma_mean:.1f} (umbral {settings['black_luma']}) durante {segment.duration:.2f} s."
                    + CAVEAT,
                    "Quita el tramo negro o sustitúyelo por un plano del reloj en movimiento. Un negro largo se comporta como un fotograma fijo.",
                    max(confidence, 0.85 if segment.luma_mean < 8 else confidence),
                    "La confianza sube si la luminancia está muy por debajo del umbral de negro y la MAD sigue siendo baja.",
                    "luma_mean",
                    segment.luma_mean,
                    f"Negro si mean(gris) ≤ {settings['black_luma']} y std(gris) ≤ {settings['black_std']}.",
                    metrics,
                    severity_value,
                )
            )
        elif segment.label == "zoom":
            findings.append(
                _finding(
                    "zoom",
                    _severity_for_hold(segment.duration, settings),
                    segment.start_s,
                    segment.end_s,
                    "Zoom digital sobre una imagen con poco cambio de contenido",
                    (
                        f"El flujo encaja con un zoom radial de {segment.zoom_per_s:.3f} 1/s "
                        f"y un residual de {segment.residual_ratio:.2f} durante {segment.duration:.2f} s. "
                        "Es el patrón de un acercamiento digital, no de un movimiento de muñeca."
                        + CAVEAT
                    ),
                    "Sustituye el zoom sobre la foto por un plano donde se mueva la cámara, la muñeca o el reloj. Un recorte lento de una imagen fija sigue siendo una imagen fija.",
                    confidence,
                    "Confianza del ajuste radial: más alta cuando el residual respecto al flujo es bajo y la MAD no corresponde a un corte.",
                    "zoom_per_s",
                    segment.zoom_per_s,
                    "s = sum(flujo · vector_al_centro) / sum(|vector_al_centro|^2); zoom_por_segundo = |s| / dt.",
                    metrics,
                    severity_value,
                )
            )
        else:
            kind = "frozen" if segment.label == "frozen" else "static"
            title = "Fotograma congelado o fotografía sostenida" if kind == "frozen" else "Segmento con variación visual casi nula"
            if end_card:
                title = "Posible pantalla final estática"
            why = (
                f"Entre {segment.start_s:.2f} s y {segment.end_s:.2f} s la MAD media es {segment.mad:.4f} "
                f"(umbral estático {settings['static_mad']}). El flujo medio es {segment.flow_px_s:.2f} px/s "
                f"y el de la zona con más movimiento es {segment.peak_flow_px_s:.2f} px/s "
                f"(umbral de zona {settings['static_flow_px_s']}). "
                f"La fracción de píxeles que cambian es {segment.change_fraction:.3f}."
                + CAVEAT
            )
            if end_card:
                advice = (
                    "La pantalla final queda fija. Revisa si ese cierre se ve como una foto o un logotipo sostenido. "
                    "Acortarlo o cerrar con el reloj en movimiento reduce el tramo quieto. "
                    "La duración, por sí sola, no demuestra una sanción."
                )
            elif kind == "frozen":
                advice = (
                    "Este tramo no tiene movimiento medible. Regraba el segundo con la muñeca girando el reloj "
                    "o con un travelling corto. No basta con alargar una foto."
                )
            else:
                advice = (
                    "Hay algo de cambio, pero queda por debajo del umbral de movimiento. Añade un gesto real "
                    "o un cambio de perspectiva; un temblor mínimo puede seguir viéndose como foto."
                )
            findings.append(
                _finding(
                    "end_card" if end_card else kind,
                    _severity_for_hold(segment.duration, settings),
                    segment.start_s,
                    segment.end_s,
                    title,
                    why,
                    advice,
                    confidence,
                    CONFIDENCE_BASIS,
                    "mad",
                    segment.mad,
                    (
                        "Congelado si MAD ≤ umbral_congelado, el flujo máximo entre 16 zonas ≤ umbral_flujo_congelado "
                        "y la fracción de píxeles con diferencia > 12 niveles ≤ 0.012. "
                        "Casi estático usa los umbrales estáticos y fracción ≤ 0.025. "
                        + MAD_FORMULA
                    ),
                    metrics,
                    severity_value,
                )
            )
    if slideshow:
        holds = [
            segment.duration
            for segment in segments
            if segment.label in ("frozen", "static", "zoom") and segment.duration >= float(settings["slideshow_min_hold_s"])
        ]
        findings.append(
            _finding(
                "slideshow",
                "alto",
                0.0,
                duration,
                "Presentación de imágenes con cambios de plano",
                (
                    f"Hay al menos {settings['slideshow_min_count']} tramos de baja variación "
                    f"de {settings['slideshow_min_hold_s']} s o más, separados por cortes. "
                    "Un cambio de escena no cuenta como movimiento dentro del plano. "
                    "El patrón no demuestra por sí solo una sanción."
                ),
                "No publiques una sucesión de fotos del reloj, aunque haya fundidos. Graba planos continuos en los que el producto y la cámara se muevan.",
                0.8,
                "La confianza de este patrón es fija en 0.80 cuando se cumple el conteo de tramos; no es una probabilidad de sanción.",
                "slideshow_holds",
                float(sum(1 for segment in segments if segment.label in ("frozen", "static", "zoom") and segment.duration >= float(settings["slideshow_min_hold_s"]))),
                f"Patrón si los tramos congelados, estáticos o de zoom de ≥ {settings['slideshow_min_hold_s']} s son ≥ {settings['slideshow_min_count']}.",
                {"duration_s": duration},
                _technical_severity(max(holds, default=0.0), settings),
                "Gravedad del tramo quieto más largo dentro del patrón. No suma otra vez en la fórmula y no es una sanción.",
            )
        )
    if loop is not None and (loop["end_s"] - loop["start_s"]) >= minimum:
        findings.append(
            _finding(
                "loop",
                "revisar",
                loop["start_s"],
                loop["end_s"],
                "Secuencia visual repetida",
                (
                    f"Una ventana con movimiento interno vuelve a aparecer con distancia media de hash "
                    f"{loop['mean_hamming']:.1f} bits (umbral {settings['loop_hamming_max']}) "
                    f"y periodo de {loop['period_s']:.2f} s."
                ),
                "Revisa el intervalo y decide si ese plano debe cambiar. "
                "Esta medición no afirma que el bucle infrinja las políticas de TikTok.",
                round(_clamp(1.0 - loop["mean_hamming"] / 16.0), 3),
                "Confianza = 1 − (distancia media de hash / 16), recortada a [0, 1]. El hash es 8×8.",
                "mean_hamming",
                loop["mean_hamming"],
                "Hash medio: cada bit compara un bloque 8×8 con la media del fotograma. Se exige movimiento interno para no marcar un congelado como bucle.",
                {"period_s": loop["period_s"]},
                _technical_severity(loop["end_s"] - loop["start_s"], settings),
            )
        )
    for start_s, end_s, corr in _aspect_segments(intervals):
        aspect_confidence = round(
            _clamp((float(settings["aspect_hist_max"]) - corr) / max(float(settings["aspect_hist_max"]), 1e-6)),
            3,
        )
        findings.append(
            _finding(
                "aspect_change",
                "revisar",
                start_s,
                end_s,
                "El centro cambia con el entorno quieto",
                (
                    f"La correlación HSV del centro baja a {corr:.2f} (umbral {settings['aspect_hist_max']}) "
                    "mientras el borde y el flujo siguen bajos. Puede ser un cambio de diseño, un reflejo o una deformación. "
                    "No se afirma la causa y no es una sanción."
                ),
                "Compara estos dos instantes con las fotos reales del reloj: caja, esfera, agujas, correa y logotipo. Si el diseño salta, vuelve a generar o a grabar ese plano.",
                aspect_confidence,
                "Confianza = (umbral_de_correlación − correlación_central) / umbral, recortada a [0, 1].",
                "center_hist_corr",
                corr,
                "Correlación de histogramas HSV (tono y saturación) del 40 % central del fotograma.",
                {"center_hist_corr": corr},
                round(aspect_confidence * 100.0, 2),
                "100 × (umbral − correlación central) / umbral. Gravedad del salto de color, no un dictamen de producto falso ni una sanción.",
            )
        )
    for index, finding in enumerate(findings, start=1):
        finding["id"] = f"{finding['type']}-{index}"
    return findings


def shot_metrics(segments: list[Segment], intervals: list[Interval], duration: float) -> dict:
    """Duración de cada plano, proporción quieta, transiciones y fotogramas repetidos."""
    shots: list[dict] = []
    current: dict | None = None
    for segment in segments:
        if segment.label == "cut":
            if current is not None:
                shots.append(current)
                current = None
            continue
        if current is None:
            current = {
                "start_s": segment.start_s,
                "end_s": segment.end_s,
                "low_variation_s": 0.0,
                "motion_s": 0.0,
            }
        current["end_s"] = segment.end_s
        if segment.label in LOW_VARIATION:
            current["low_variation_s"] += segment.duration
        elif segment.label == "motion":
            current["motion_s"] += segment.duration
    if current is not None:
        shots.append(current)
    cleaned = []
    for shot in shots:
        length = max(0.0, shot["end_s"] - shot["start_s"])
        cleaned.append(
            {
                "start_s": round(shot["start_s"], 3),
                "end_s": round(shot["end_s"], 3),
                "duration_s": round(length, 3),
                "low_variation_s": round(shot["low_variation_s"], 3),
                "motion_s": round(shot["motion_s"], 3),
                "static_ratio": round(shot["low_variation_s"] / length, 3) if length else 0.0,
            }
        )
    non_cut = [item for item in intervals if item.label != "cut"]
    frozen = [item for item in non_cut if item.label == "frozen"]
    low = sum(segment.duration for segment in segments if segment.label in LOW_VARIATION)
    return {
        "shots": cleaned,
        "shot_count": len(cleaned),
        "transition_count": sum(1 for segment in segments if segment.label == "cut"),
        "repeated_frame_ratio": round(len(frozen) / len(non_cut), 3) if non_cut else 0.0,
        "static_ratio": round(low / duration, 3) if duration else 0.0,
    }


def category_from_score(score: float, slideshow: bool, longest: float, findings: list[dict], settings: dict) -> str:
    if slideshow or longest >= float(settings["high_hold_s"]) or score >= 55:
        return "riesgo_alto"
    if score >= 25 or any(item["severity"] in ("alto", "revisar") for item in findings):
        return "revisar"
    return "sin_alertas_importantes"


def analyze_samples(samples: list[FrameSample], duration: float, settings: dict | None = None) -> dict:
    settings = {**default_thresholds(), **(settings or {})}
    if duration <= 0 and samples:
        duration = samples[-1].t
    intervals = label_intervals(samples, settings)
    segments = group_segments(intervals, duration)
    loop = detect_loop(samples, intervals, settings)
    slideshow = _slideshow(segments, settings)
    findings = build_findings(segments, intervals, loop, slideshow, duration, settings)
    raw_score, components = visual_score(duration, segments, slideshow, loop is not None, settings)
    counted = _counted(segments, settings)
    longest = max((segment.duration for segment in counted), default=0.0)
    visual_findings = [item for item in findings if item["module"] == "visual"]
    peak = max((float(item.get("technical_severity") or 0) for item in visual_findings), default=0.0)
    components = {**components, "component_sum": raw_score, "peak_severity": round(peak, 2)}
    score = round(max(raw_score, peak), 2)
    category = category_from_score(raw_score, slideshow, longest, visual_findings, settings)
    confidence, confidence_formula = detector_confidence(samples, intervals, settings)
    structure = shot_metrics(segments, intervals, duration)
    counts: dict[str, int] = {}
    for interval in intervals:
        counts[interval.label] = counts.get(interval.label, 0) + 1
    motion_s = sum(segment.duration for segment in segments if segment.label == "motion")
    cut_s = sum(segment.duration for segment in segments if segment.label == "cut")
    return {
        "duration_s": round(duration, 3),
        "sample_count": len(samples),
        "segments": [
            {
                "start_s": round(segment.start_s, 3),
                "end_s": round(segment.end_s, 3),
                "label": segment.label,
                "mad": round(segment.mad, 4),
                "flow_px_s": round(segment.flow_px_s, 3),
            }
            for segment in segments
        ],
        "interval_counts": counts,
        "real_motion_s": round(motion_s, 3),
        "cut_s": round(cut_s, 3),
        "cut_count": sum(1 for segment in segments if segment.label == "cut"),
        "low_variation_s": round(sum(segment.duration for segment in counted), 3),
        "longest_low_variation_s": round(longest, 3),
        "slideshow": slideshow,
        "loop": loop is not None,
        "loop_observation": _loop_observation(loop, settings),
        "shots": structure["shots"],
        "shot_count": structure["shot_count"],
        "transition_count": structure["transition_count"],
        "repeated_frame_ratio": structure["repeated_frame_ratio"],
        "static_ratio": structure["static_ratio"],
        "risk_score": score,
        "component_sum": raw_score,
        "technical_severity_peak": round(peak, 2),
        "components": components,
        "score_formula": (
            score_formula(settings)
            + f" En este video la suma de componentes es {raw_score:.2f} y la gravedad técnica máxima es {peak:.2f}. "
            + f"El riesgo visual mostrado es {score:.2f}."
        ),
        "category": category,
        "confidence": confidence,
        "confidence_formula": confidence_formula,
        "findings": findings,
    }


def analyze_video(path: str, settings: dict | None = None, progress=None) -> tuple[dict, list[FrameSample]]:
    settings = {**default_thresholds(), **(settings or {})}
    if progress:
        progress(0.05, "Midiendo movimiento y al presentador")
    samples, duration = sample_video(path, settings)
    if progress:
        progress(0.45, "Midiendo movimiento y al presentador")
    motion = analyze_samples(samples, duration, settings)
    # La persona y el fotograma fijo se miden sobre el archivo. No cambian
    # risk_score ni technical_severity_peak: el informe aplica el ajuste al
    # armar el riesgo global, para no mezclarlo con la suma de píxeles quietos.
    from app.participation import assess, presence_finding, still_frame_finding

    if progress:
        progress(0.55, "Midiendo al presentador y las manos")
    try:
        participation = assess(path)
    except Exception as exc:  # noqa: BLE001 — sin modelo, el informe sigue con la medición de píxeles
        participation = {"available": False, "detail": f"No se pudo medir al presentador: {exc}"}
    if progress:
        progress(1.0, "Midiendo movimiento y al presentador")
    motion["participation"] = participation
    extra = presence_finding(participation)
    if extra is not None:
        motion["findings"].append(extra)
    still = still_frame_finding(participation)
    if still is not None:
        motion["findings"].append(still)
        if float(participation.get("still_frame_risk") or 0) >= 55:
            motion["category"] = "riesgo_alto"
    return motion, samples
