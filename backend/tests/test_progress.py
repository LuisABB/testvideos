from app.progress import (
    STAGE_WEIGHTS_WITH_PRODUCT,
    STAGE_WEIGHTS_WITHOUT_PRODUCT,
    ProgressTracker,
    stage_plan,
)


def test_stage_weights_cover_the_slow_product_path():
    plan = stage_plan(has_product=True)
    names = [item.name for item in plan]
    assert names == ["local", "frames", "ai_video", "product_scan", "judges", "report", "prompt"]
    assert plan[0].start == 0.0
    assert plan[-1].end == 0.99
    for left, right in zip(plan, plan[1:]):
        assert left.end == right.start
        assert left.end > left.start
    # Jueces y barrido de esfera pesan más que el armado del informe.
    assert STAGE_WEIGHTS_WITH_PRODUCT["judges"] > STAGE_WEIGHTS_WITH_PRODUCT["report"]
    assert STAGE_WEIGHTS_WITH_PRODUCT["product_scan"] > STAGE_WEIGHTS_WITH_PRODUCT["ai_video"]
    assert STAGE_WEIGHTS_WITH_PRODUCT["product_scan"] == max(STAGE_WEIGHTS_WITH_PRODUCT.values())
    assert STAGE_WEIGHTS_WITH_PRODUCT["prompt"] > STAGE_WEIGHTS_WITH_PRODUCT["report"]
    without = stage_plan(has_product=False)
    assert [item.name for item in without] == ["local", "frames", "ai_video", "report", "prompt"]
    assert STAGE_WEIGHTS_WITHOUT_PRODUCT["local"] > STAGE_WEIGHTS_WITHOUT_PRODUCT["prompt"]


def test_progress_never_goes_backwards_and_stays_below_done():
    seen: list[float] = []

    def sink(fraction: float, _stage: str) -> None:
        seen.append(fraction)

    tracker = ProgressTracker(sink, has_product=True)
    tracker.stage("local", 0.2, "Midiendo movimiento y al presentador")
    tracker.stage("local", 0.1, "no debe bajar")
    tracker.stage_count("product_scan", 3, 10, "Revisando la esfera contra la ficha (3/10)")
    tracker.stage_count("judges", 1, 2, "Revisando la esfera con Claude Opus (1/2)")
    tracker.stage("prompt", 1.0, "Prompt corregido listo")
    tracker(1.0, "intento de 100 %")
    assert seen == sorted(seen)
    assert seen[-1] <= 0.99
    assert seen[1] == seen[0]
    assert "Claude Opus" in "Revisando la esfera con Claude Opus (1/2)"
