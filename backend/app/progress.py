"""Avance del análisis con pesos por etapa. El 100 % solo llega al terminar."""

from __future__ import annotations

from dataclasses import dataclass


# Pesos relativos. Medidos en esta máquina sobre un video etiquetado de 15,07 s
# (FALSE/7684497442854718740) con fotos de esfera de la ficha, el mismo tipo de
# caso que el CURREN 8321 de ~15 s. No había clave de API, así que jueces y
# prompt usan los tiempos documentados: Claude Opus ~10-15 s, en paralelo con GPT.
#
#   sample_video          1,44 s
#   analyze_samples       0,92 s
#   participation         9,27 s
#   grab_frames denso     1,78 s   (151 fotogramas)
#   OCR                   17,22 s
#   dial_inspect        473,31 s   (40 observaciones)
#   jueces (documentado) ~15 s en paralelo
#   prompt (estimado)    ~20 s
#
# El barrido de la esfera es la etapa más larga. Jueces y prompt siguen teniendo
# tramo propio para que el porcentaje no se quede quieto al final.
STAGE_WEIGHTS_WITH_PRODUCT = {
    "local": 10.0,
    "frames": 8.0,
    "ai_video": 3.0,
    "product_scan": 49.0,
    "judges": 16.0,
    "report": 4.0,
    "prompt": 10.0,
}

STAGE_WEIGHTS_WITHOUT_PRODUCT = {
    "local": 36.0,
    "frames": 34.0,
    "ai_video": 8.0,
    "report": 8.0,
    "prompt": 14.0,
}

STAGE_LABELS = {
    "local": "Midiendo movimiento y al presentador",
    "frames": "Leyendo fotogramas, texto y audio",
    "ai_video": "Revisando el video con el módulo de IA",
    "product_scan": "Revisando la esfera contra la ficha",
    "judges": "Revisando la esfera con los jueces",
    "report": "Armando el informe",
    "prompt": "Redactando el prompt corregido",
}


@dataclass(frozen=True)
class StageSpan:
    name: str
    start: float
    end: float
    label: str


def stage_plan(*, has_product: bool) -> list[StageSpan]:
    weights = STAGE_WEIGHTS_WITH_PRODUCT if has_product else STAGE_WEIGHTS_WITHOUT_PRODUCT
    total = sum(weights.values()) or 1.0
    cursor = 0.0
    spans: list[StageSpan] = []
    names = list(weights)
    for index, name in enumerate(names):
        share = weights[name] / total
        # El último tramo llega a 0.99. El 1.0 lo pone main.py al marcar «Listo».
        end = 0.99 if index == len(names) - 1 else round(cursor + share * 0.99, 4)
        spans.append(StageSpan(name=name, start=round(cursor, 4), end=end, label=STAGE_LABELS[name]))
        cursor = end
    return spans


class ProgressTracker:
    """Envuelve el callback de avance. Nunca baja el porcentaje ni llega a 1."""

    def __init__(self, sink, *, has_product: bool):
        self._sink = sink
        self._last = 0.0
        self._spans = {item.name: item for item in stage_plan(has_product=has_product)}
        self.has_product = has_product

    def span(self, name: str) -> StageSpan:
        if name in self._spans:
            return self._spans[name]
        return StageSpan(name=name, start=self._last, end=min(0.99, self._last + 0.01), label=STAGE_LABELS.get(name, name))

    def __call__(self, fraction: float, stage: str) -> None:
        value = max(0.0, min(0.99, float(fraction)))
        if value < self._last:
            value = self._last
        self._last = value
        self._sink(value, stage)

    def stage(self, name: str, sub: float = 0.0, detail: str = "") -> None:
        span = self.span(name)
        clamped = max(0.0, min(1.0, float(sub)))
        fraction = span.start + (span.end - span.start) * clamped
        label = detail.strip() or span.label
        self(fraction, label)

    def stage_count(self, name: str, done: int, total: int, detail: str) -> None:
        total = max(1, int(total))
        done = max(0, min(int(done), total))
        self.stage(name, done / total, detail)
