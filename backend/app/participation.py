"""Persona, manos y movimiento real frente a una foto animada.

La sanción documentada en esta cuenta es «Still Frame Content»: presentador y
producto en imágenes fijas sobre un fondo que no cambia. Un paneo, un zoom o
un temblor que se explican con una sola homografía no son movimiento del reloj
ni de quien lo enseña. OpenCV 5 no trae el detector de personas HOG ni los
cascades Haar; el rostro sale de YuNet (OpenCV DNN, modelo Apache-2.0 de
opencv_zoo) y las manos y la pose de MediaPipe Tasks (modelos float16 de
Google, también Apache-2.0). No hace falta una clave de IA.

Umbral de movimiento del cuerpo, medido a 4 muestras por segundo en un
fotograma de 240×320 con los puntos de hombros, codos, muñecas y cadera:

- En los videos penalizados donde hay un presentador, la forma de la pose
  dentro del mismo plano cambia con mediana cerca de 0,03 (ruido del detector
  sobre una foto).
- En los videos aceptados, esa mediana queda en 0,09 o más: el cuerpo cambia
  de verdad dentro del plano.
- El corte 0,09 está en ese hueco. Con 18 videos el margen es fino (el caso
  penalizado más alto midió 0,086). No es una probabilidad de sanción.
"""

from __future__ import annotations

import os
import threading
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("GLOG_minloglevel", "2")

_MODEL_DIR = Path(__file__).resolve().parent / "models"
_YUNET = _MODEL_DIR / "face_detection_yunet_2023mar.onnx"
_HAND = _MODEL_DIR / "hand_landmarker.task"
_POSE = _MODEL_DIR / "pose_landmarker_lite.task"

# Deriva de la pose normalizada, dentro de un mismo plano, a ~4 Hz.
REAL_POSE_MEDIAN = 0.09
REAL_POSE_SINGLE = 0.15
REAL_HAND_MEDIAN = 0.15
# Ancho de hombros / ancho del cuadro. Por debajo, MediaPipe a veces marca
# una pose diminuta sobre la esfera del reloj, sin persona.
PERSON_SHOULDER = 0.12
# Una pose chica solo cuenta si en los dos fotogramas hay una mano de este tamaño.
REAL_HAND_SIZE = 0.10
# true_06 se queda quieto al inicio y se mueve después: la mediana baja, pero
# hay pares locales de una pose de persona que cambian al menos esto.
LOCAL_POSE_BURST = 0.10
# Al girar, el ancho de hombros puede bajar un poco de 0,12. Un par mixto
# cuenta para ese movimiento local solo si el hombro más chico sigue en 0,10.
# Una esfera de 0,03–0,09 no entra.
TURN_SHOULDER = 0.10
_POSE_INDEXES = (11, 12, 13, 14, 15, 16, 23, 24)


def _shape(points: np.ndarray) -> np.ndarray:
    centered = points - points.mean(axis=0)
    return centered / (np.linalg.norm(centered) + 1e-6)


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    return float(np.median(np.array(values, dtype=np.float32)))


@lru_cache(maxsize=1)
def _detectors():
    if not (_YUNET.is_file() and _HAND.is_file() and _POSE.is_file()):
        missing = [str(path.name) for path in (_YUNET, _HAND, _POSE) if not path.is_file()]
        raise FileNotFoundError("Faltan modelos de persona: " + ", ".join(missing))
    import mediapipe as mp
    from mediapipe.tasks.python.core import base_options as base_options_lib
    from mediapipe.tasks.python.vision import hand_landmarker, pose_landmarker
    from mediapipe.tasks.python.vision.core import vision_task_running_mode as running_mode

    hand = hand_landmarker.HandLandmarker.create_from_options(
        hand_landmarker.HandLandmarkerOptions(
            base_options=base_options_lib.BaseOptions(model_asset_path=str(_HAND)),
            running_mode=running_mode.VisionTaskRunningMode.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=0.3,
            min_hand_presence_confidence=0.3,
        )
    )
    pose = pose_landmarker.PoseLandmarker.create_from_options(
        pose_landmarker.PoseLandmarkerOptions(
            base_options=base_options_lib.BaseOptions(model_asset_path=str(_POSE)),
            running_mode=running_mode.VisionTaskRunningMode.IMAGE,
            num_poses=1,
            min_pose_detection_confidence=0.3,
            min_pose_presence_confidence=0.3,
        )
    )
    face = cv2.FaceDetectorYN.create(str(_YUNET), "", (240, 320), 0.5, 0.3, 5000)
    return mp, hand, pose, face


def _point_coverage(points: np.ndarray, width: int, height: int) -> float:
    """Fracción de una rejilla 4×4 con algún punto. Una foto llena el cuadro; un objeto, no."""
    if len(points) == 0 or width < 4 or height < 4:
        return 0.0
    cells = set()
    for x, y in points:
        gx = min(3, max(0, int(x / width * 4)))
        gy = min(3, max(0, int(y / height * 4)))
        cells.add((gx, gy))
    return len(cells) / 16.0


def _same_shot(prev_gray: np.ndarray, gray: np.ndarray, orb, matcher) -> tuple[bool, float, str]:
    """Devuelve (mismo_plano, mad, clase) donde clase es frozen, global, local o cut."""
    mad = float(cv2.absdiff(prev_gray, gray).mean())
    if mad < 2.0:
        return True, mad, "frozen"
    keypoints_a, desc_a = orb.detectAndCompute(prev_gray, None)
    keypoints_b, desc_b = orb.detectAndCompute(gray, None)
    if desc_a is None or desc_b is None or len(desc_a) < 12 or len(desc_b) < 12 or mad >= 30:
        return False, mad, "cut" if mad >= 28 else "local"
    matches = sorted(matcher.match(desc_a, desc_b), key=lambda item: item.distance)[:80]
    if len(matches) < 12:
        return False, mad, "cut" if mad >= 28 else "local"
    src = np.float32([keypoints_a[item.queryIdx].pt for item in matches]).reshape(-1, 1, 2)
    dst = np.float32([keypoints_b[item.trainIdx].pt for item in matches]).reshape(-1, 1, 2)
    homography, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
    inlier = float(mask.mean()) if mask is not None else 0.0
    same = inlier >= 0.55 and mad < 28
    if homography is None or inlier < 0.45 or mask is None:
        return False, mad, "cut" if mad >= 28 else "local"
    height, width = gray.shape
    inlier_pts = src[mask.ravel().astype(bool)].reshape(-1, 2)
    coverage = _point_coverage(inlier_pts, width, height)
    warped = cv2.warpPerspective(prev_gray, homography, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    border = 8
    residual = float(cv2.absdiff(warped, gray)[border:-border, border:-border].mean()) if height > 20 else mad
    # Una foto paneada tiene textura en casi todo el cuadro y el residual queda bajo.
    # Un objeto sobre un fondo liso concentra los puntos: la homografía solo describe ese objeto.
    if coverage < 0.35:
        return same, mad, "local"
    if same and residual < 12.0:
        return True, mad, "global"
    if residual >= 12.0 and mad < 28:
        return same, mad, "local"
    return False, mad, "cut"


def _hand_shape(landmarks) -> np.ndarray | None:
    if not landmarks:
        return None
    best = max(landmarks, key=lambda item: float(np.ptp([point.x for point in item])))
    return _shape(np.array([[point.x, point.y] for point in best], dtype=np.float32))


def _pose_shape(landmarks) -> np.ndarray | None:
    if not landmarks:
        return None
    person = landmarks[0]
    subset = [person[index] for index in _POSE_INDEXES]
    if float(np.mean([point.visibility for point in subset])) <= 0.3:
        return None
    return _shape(np.array([[point.x, point.y] for point in subset], dtype=np.float32))


def _pose_scale(landmarks) -> float | None:
    """Ancho de hombros normalizado al ancho del cuadro. None si no hay pose usable."""
    if _pose_shape(landmarks) is None:
        return None
    person = landmarks[0]
    return abs(float(person[11].x) - float(person[12].x))


def _hand_scale(landmarks) -> float | None:
    """Lado mayor de la caja de la mano, en coordenadas normalizadas."""
    if not landmarks:
        return None
    best = max(landmarks, key=lambda item: float(np.ptp([point.x for point in item])))
    width = float(np.ptp([point.x for point in best]))
    height = float(np.ptp([point.y for point in best]))
    return max(width, height)


def _is_person_pose(scale: float | None) -> bool:
    return scale is not None and scale >= PERSON_SHOULDER


def _real_hand(scale: float | None) -> bool:
    return scale is not None and scale >= REAL_HAND_SIZE


def select_pose_moves(pairs: list[dict]) -> tuple[list[float], bool]:
    """Pares de pose que entran a la mediana.

    Sin ningún par de poses de persona, se devuelven todos los pares: así un
    primer plano de muñeca, sin hombros anchos, conserva la regla anterior.
    Si hay poses de persona, se ignoran los pares mixtos y las poses chicas
    sin una mano de tamaño real en los dos fotogramas.
    """
    person_pairs = [
        pair for pair in pairs
        if _is_person_pose(pair.get("scale_a")) and _is_person_pose(pair.get("scale_b"))
    ]
    if not person_pairs:
        return [float(pair["motion"]) for pair in pairs], True
    moves = []
    for pair in pairs:
        left = _is_person_pose(pair.get("scale_a"))
        right = _is_person_pose(pair.get("scale_b"))
        if left and right:
            moves.append(float(pair["motion"]))
        elif not left and not right and _real_hand(pair.get("hand_a")) and _real_hand(pair.get("hand_b")):
            moves.append(float(pair["motion"]))
    return moves, False


def select_hand_moves(pairs: list[dict], fallback: bool) -> list[float]:
    if fallback:
        return [float(pair["motion"]) for pair in pairs]
    return [
        float(pair["motion"])
        for pair in pairs
        if _real_hand(pair.get("scale_a")) and _real_hand(pair.get("scale_b"))
    ]


def local_pose_bursts(pairs: list[dict]) -> int:
    """Pares locales de una pose de persona que sí se mueven.

    Un par mixto cuenta solo si el hombro más chico sigue cerca del corte
    (giro del mismo cuerpo). Una pose diminuta de esfera no cuenta.
    """
    count = 0
    for pair in pairs:
        if pair.get("kind") != "local" or float(pair["motion"]) < LOCAL_POSE_BURST:
            continue
        left = float(pair.get("scale_a") or 0.0)
        right = float(pair.get("scale_b") or 0.0)
        if left >= PERSON_SHOULDER and right >= PERSON_SHOULDER:
            count += 1
        elif max(left, right) >= PERSON_SHOULDER and min(left, right) >= TURN_SHOULDER:
            count += 1
    return count


def _real_presenter(pose_median: float, pose_pairs: int, hand_median: float, hand_pairs: int) -> bool:
    if pose_pairs >= 2 and pose_median >= REAL_POSE_MEDIAN:
        return True
    if pose_pairs >= 1 and pose_median >= REAL_POSE_SINGLE:
        return True
    return hand_pairs >= 2 and hand_median >= REAL_HAND_MEDIAN


def presenter_is_real(pose_pairs: list[dict], hand_pairs: list[dict]) -> dict:
    """Decide si hay movimiento real de presentador a partir de los pares ya medidos."""
    pose_moves, fallback = select_pose_moves(pose_pairs)
    hand_moves = select_hand_moves(hand_pairs, fallback)
    pose_median = _median(pose_moves)
    hand_median = _median(hand_moves)
    bursts = 0 if fallback else local_pose_bursts(pose_pairs)
    real = _real_presenter(pose_median, len(pose_moves), hand_median, len(hand_moves))
    if not fallback and bursts >= 2:
        real = True
    person_pairs = sum(
        1 for pair in pose_pairs
        if _is_person_pose(pair.get("scale_a")) and _is_person_pose(pair.get("scale_b"))
    )
    return {
        "real_presenter_motion": real,
        "pose_fallback": fallback,
        "pose_moves": pose_moves,
        "hand_moves": hand_moves,
        "pose_motion_median": pose_median,
        "hand_motion_median": hand_median,
        "person_pose_pairs": person_pairs,
        "local_pose_bursts": bursts,
    }


def _still_risk(duration: float, frozen_s: float, global_s: float, local_s: float, real: bool) -> float:
    if real or duration <= 0:
        return 0.0
    # Un clip corto con un objeto que se desplaza de verdad (las pruebas sintéticas)
    # no es una foto animada. Un anuncio largo sin presentador que se mueva, sí.
    if duration < 8.0 and local_s >= 0.55 * duration and (frozen_s + global_s) < 0.45 * duration:
        return 0.0
    span = max(frozen_s + global_s, max(0.0, duration - local_s))
    risk = min(100.0, span / 4.0 * 100.0)
    if duration >= 8.0:
        risk = max(risk, 62.0)
    return round(risk, 2)


_ASSESS_LOCK = threading.Lock()


def assess(path: str) -> dict:
    """Mide persona, manos y si el movimiento es de un sujeto o de una foto.

    YuNet y MediaPipe no se pueden usar a la vez desde dos análisis. Un candado
    evita que un video en paralelo se quede sin medición y pierda el riesgo.
    """
    with _ASSESS_LOCK:
        try:
            return _assess_locked(path)
        except Exception:
            _detectors.cache_clear()
            raise


def _assess_locked(path: str) -> dict:
    mp, hand_detector, pose_detector, face_detector = _detectors()
    capture = cv2.VideoCapture(path)
    if not capture.isOpened():
        return {"available": False, "detail": "No se pudo abrir el video para detectar personas."}
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 30.0)
    frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
    duration = frame_count / fps if fps > 1e-3 and frame_count > 0 else 0.0
    step = max(1, int(round(fps / 4.0)))
    orb = cv2.ORB_create(500)
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    prev_gray = None
    prev_hand = None
    prev_pose = None
    prev_hand_scale = None
    prev_pose_scale = None
    pose_pair_rows: list[dict] = []
    hand_pair_rows: list[dict] = []
    faces = hands = poses = samples = 0
    frozen_s = global_s = local_s = cut_s = 0.0
    index = 0
    dt = step / fps if fps else 0.25
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        if index % step != 0 or frame is None:
            index += 1
            continue
        index += 1
        small = cv2.resize(frame, (240, 320))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        samples += 1
        face_detector.setInputSize((small.shape[1], small.shape[0]))
        detected = face_detector.detect(small)
        found = detected[1] if isinstance(detected, tuple) else None
        if found is not None and len(found):
            faces += 1
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        hand_result = hand_detector.detect(image)
        pose_result = pose_detector.detect(image)
        hand_shape = _hand_shape(hand_result.hand_landmarks)
        pose_shape = _pose_shape(pose_result.pose_landmarks)
        hand_scale = _hand_scale(hand_result.hand_landmarks)
        pose_scale = _pose_scale(pose_result.pose_landmarks)
        if hand_shape is not None:
            hands += 1
        if pose_shape is not None:
            poses += 1
        same = False
        kind = "cut"
        if prev_gray is not None:
            same, _mad, kind = _same_shot(prev_gray, gray, orb, matcher)
            if kind == "frozen":
                frozen_s += dt
            elif kind == "global":
                global_s += dt
            elif kind == "local":
                local_s += dt
            else:
                cut_s += dt
        if same and prev_hand is not None and hand_shape is not None:
            hand_pair_rows.append({
                "motion": float(np.mean(np.linalg.norm(prev_hand - hand_shape, axis=1))),
                "scale_a": prev_hand_scale,
                "scale_b": hand_scale,
            })
        if same and prev_pose is not None and pose_shape is not None:
            pose_pair_rows.append({
                "motion": float(np.mean(np.linalg.norm(prev_pose - pose_shape, axis=1))),
                "kind": kind,
                "scale_a": prev_pose_scale,
                "scale_b": pose_scale,
                "hand_a": prev_hand_scale,
                "hand_b": hand_scale,
            })
        prev_gray = gray
        prev_hand = hand_shape
        prev_pose = pose_shape
        prev_hand_scale = hand_scale
        prev_pose_scale = pose_scale
    capture.release()
    if duration <= 0:
        duration = samples * dt
    decision = presenter_is_real(pose_pair_rows, hand_pair_rows)
    pose_moves = decision["pose_moves"]
    hand_moves = decision["hand_moves"]
    pose_median = decision["pose_motion_median"]
    hand_median = decision["hand_motion_median"]
    real = decision["real_presenter_motion"]
    still = _still_risk(duration, frozen_s, global_s, local_s, real)
    detail = (
        f"Rostro en {faces}/{samples} muestras, manos en {hands}/{samples}, "
        f"pose en {poses}/{samples}. "
        f"Cambio de pose dentro del plano: mediana {pose_median:.3f} en {len(pose_moves)} pares "
        f"(corte de movimiento real {REAL_POSE_MEDIAN} si hay al menos 2 pares; "
        f"un solo par cuenta desde {REAL_POSE_SINGLE}). "
        f"Pares de pose de persona {decision['person_pose_pairs']}, "
        f"pares locales con movimiento {decision['local_pose_bursts']}"
        f"{', sin filtro de tamaño' if decision['pose_fallback'] else ''}. "
        f"Cambio de la mano: mediana {hand_median:.3f} en {len(hand_moves)} pares. "
        f"Segundos foto/zoom {global_s:.2f}, congelados {frozen_s:.2f}, "
        f"movimiento local {local_s:.2f}, cortes {cut_s:.2f}."
    )
    return {
        "available": True,
        "detail": detail,
        "duration_s": round(duration, 3),
        "samples": samples,
        "face_hits": faces,
        "hand_hits": hands,
        "pose_hits": poses,
        "face_fraction": round(faces / samples, 3) if samples else 0.0,
        "hand_fraction": round(hands / samples, 3) if samples else 0.0,
        "pose_fraction": round(poses / samples, 3) if samples else 0.0,
        "pose_motion_median": round(pose_median, 4),
        "pose_pairs": len(pose_moves),
        "pose_pairs_raw": len(pose_pair_rows),
        "person_pose_pairs": decision["person_pose_pairs"],
        "local_pose_bursts": decision["local_pose_bursts"],
        "pose_fallback": decision["pose_fallback"],
        "hand_motion_median": round(hand_median, 4),
        "hand_pairs": len(hand_moves),
        "hand_pairs_raw": len(hand_pair_rows),
        "real_presenter_motion": real,
        "discount_static_peak": real,
        "global_motion_s": round(global_s, 3),
        "frozen_s": round(frozen_s, 3),
        "local_motion_s": round(local_s, 3),
        "cut_motion_s": round(cut_s, 3),
        "still_frame_risk": still,
        "thresholds": {
            "pose_median": REAL_POSE_MEDIAN,
            "pose_single": REAL_POSE_SINGLE,
            "hand_median": REAL_HAND_MEDIAN,
            "person_shoulder": PERSON_SHOULDER,
            "real_hand_size": REAL_HAND_SIZE,
            "local_pose_burst": LOCAL_POSE_BURST,
            "sample_hz": 4.0,
        },
    }


_IGNORED_WHEN_REAL = {"end_card", "frozen", "static", "loop"}


def adjusted_visual_scores(motion: dict) -> tuple[float, float, str]:
    """Riesgo visual y gravedad que entran al riesgo global.

    Si hay un presentador que se mueve dentro del plano, una pantalla final,
    un tramo de píxeles quietos o un bucle corto no fijan el piso del riesgo:
    en los videos aceptados esos hallazgos medían quietud de píxeles mientras
    la persona sí se movía. Si no hay ese movimiento y el video no es un objeto
    que se desplaza de verdad, el riesgo de fotograma fijo sí fija el piso.
    """
    risk = float(motion.get("risk_score") or 0.0)
    peak = float(motion.get("technical_severity_peak") or 0.0)
    part = motion.get("participation") or {}
    if not part.get("available"):
        return round(risk, 2), round(peak, 2), ""
    note = ""
    if part.get("discount_static_peak"):
        kept = [
            float(item.get("technical_severity") or 0.0)
            for item in motion.get("findings") or []
            if item.get("module") == "visual"
            and item.get("type") not in _IGNORED_WHEN_REAL
            and item.get("cuenta_en_riesgo", True)
            and item.get("type") != "still_frame"
        ]
        peak = max(kept, default=0.0)
        risk = max(float(motion.get("component_sum") or 0.0), peak)
        for item in motion.get("findings") or []:
            if item.get("module") == "visual" and item.get("type") in _IGNORED_WHEN_REAL:
                item["cuenta_en_riesgo"] = False
                item["severity"] = "info"
                reason = item.get("reason") or ""
                if "no entra al riesgo global" not in reason:
                    item["reason"] = reason + (
                        " Nota: la gravedad de píxeles quietos de este tramo no entra al riesgo global "
                        "porque hay movimiento real del presentador. No es una alerta para corregir antes de publicar."
                    )
        note = (
            "Hay movimiento de una persona o de sus manos dentro del plano. "
            "La pantalla final, el tramo de píxeles quietos y el bucle corto no fijan el riesgo global: "
            "miden quietud de píxeles, no una foto del presentador. "
        )
    from app.offplatform import offplatform_peak

    extra = offplatform_peak(motion.get("findings") or [])
    if extra:
        risk = max(risk, extra)
        peak = max(peak, extra)
        note += "Un código QR o una marca de otra plataforma también fijan el piso del riesgo. "
    still = float(part.get("still_frame_risk") or 0.0)
    if still > 0:
        risk = max(risk, still)
        peak = max(peak, still)
        note += (
            "No hubo movimiento real de presentador dentro del plano. "
            f"El riesgo de fotograma fijo es {still:.2f} "
            "(mínimo 62 en un video de 8 s o más sin ese movimiento; "
            "si no, min(100, segundos sin movimiento local / 4 × 100)). "
        )
    return round(risk, 2), round(peak, 2), note


def still_frame_finding(part: dict) -> dict | None:
    risk = float(part.get("still_frame_risk") or 0.0)
    if risk <= 0 or not part.get("available"):
        return None
    duration = float(part.get("duration_s") or 0.0)
    return {
        "id": "still-frame-1",
        "module": "visual",
        "type": "still_frame",
        "severity": "alto" if risk >= 55 else "revisar",
        "cuenta_en_riesgo": True,
        "start_s": 0.0,
        "end_s": round(duration, 3),
        "title": "Fotograma fijo o presentador que no se mueve",
        "reason": (
            "No se midió movimiento de una persona o de sus manos dentro de un mismo plano. "
            f"La pose dentro del plano cambió con mediana {part.get('pose_motion_median', 0):.3f} "
            f"({part.get('pose_pairs', 0)} pares; el corte usado es {REAL_POSE_MEDIAN} con 2 pares o más). "
            f"Las manos cambiaron con mediana {part.get('hand_motion_median', 0):.3f} "
            f"({part.get('hand_pairs', 0)} pares). "
            f"Movimiento explicable como foto (homografía): {part.get('global_motion_s', 0):.2f} s. "
            f"Congelado: {part.get('frozen_s', 0):.2f} s. Movimiento local: {part.get('local_motion_s', 0):.2f} s. "
            "En los avisos de esta cuenta el motivo fue contenido con fotografías: "
            "presentador y producto en imágenes fijas sobre un fondo que no cambia. "
            "Esta cifra no es una probabilidad de sanción."
        ),
        "recommendation": (
            "Graba un plano en el que la muñeca, la mano o quien presenta el reloj se muevan de verdad. "
            "Un zoom, un paneo o un temblor sobre una foto sigue siendo una imagen fija. "
            "La política de México prohibe imágenes estáticas y el contenido sin participación activa; "
            "no publica un número de segundos."
        ),
        "confidence": 0.7,
        "confidence_basis": (
            "0.70 fijo: la pose y las manos salen de modelos locales, y el corte de movimiento "
            "se calibró con 18 videos de esta cuenta. No es una probabilidad de sanción."
        ),
        "metric_name": "pose_motion_median",
        "metric_value": round(float(part.get("pose_motion_median") or 0.0), 4),
        "metric_formula": (
            "Mediana de la distancia entre poses normalizadas en pares consecutivos del mismo plano. "
            f"Una pose cuenta como persona si el ancho de hombros es ≥ {PERSON_SHOULDER} del ancho del cuadro. "
            "Los pares mixtos y las poses chicas sin una mano real no entran, salvo que no haya ningún par de persona. "
            f"Movimiento real si esa mediana ≥ {REAL_POSE_MEDIAN} con al menos 2 pares, "
            f"o ≥ {REAL_POSE_SINGLE} con un par, o si hay al menos 2 pares locales de persona con cambio ≥ {LOCAL_POSE_BURST}, "
            f"o si la mano cambia con mediana ≥ {REAL_HAND_MEDIAN} en 2 pares."
        ),
        "metrics": {
            "pose_pairs": float(part.get("pose_pairs") or 0),
            "hand_motion_median": round(float(part.get("hand_motion_median") or 0.0), 4),
            "hand_pairs": float(part.get("hand_pairs") or 0),
            "global_motion_s": round(float(part.get("global_motion_s") or 0.0), 3),
            "local_motion_s": round(float(part.get("local_motion_s") or 0.0), 3),
            "still_frame_risk": risk,
        },
        "technical_severity": round(risk, 2),
        "technical_severity_basis": (
            "Si el video dura 8 s o más y no hay movimiento real de presentador, el piso es 62. "
            "Si no, min(100, segundos sin movimiento local / 4 s × 100). "
            "Un clip corto cuyo movimiento no cabe en una homografía no suma este piso."
        ),
        "evidence": [],
    }


def presence_finding(part: dict) -> dict | None:
    if not part.get("available"):
        return None
    samples = int(part.get("samples") or 0)
    return {
        "id": "presenter-1",
        "module": "visual",
        "type": "presenter",
        "severity": "info",
        "cuenta_en_riesgo": False,
        "start_s": 0.0,
        "end_s": round(float(part.get("duration_s") or 0.0), 3),
        "title": "Persona, rostro y manos",
        "reason": part.get("detail") or "Se buscó un presentador con modelos locales.",
        "recommendation": (
            "Si no apareces ni mueves el reloj con la mano, TikTok Shop México trata el video como "
            "contenido sin participación activa. Esta detección no aprueba el video."
        ),
        "confidence": 0.65,
        "confidence_basis": "YuNet para el rostro y MediaPipe para manos y pose, en local. No es una probabilidad de sanción.",
        "metric_name": "face_fraction",
        "metric_value": round(float(part.get("face_fraction") or 0.0), 3),
        "metric_formula": "Fracción de muestras a 4 Hz en las que YuNet ve un rostro. Las manos y la pose van en metrics.",
        "metrics": {
            "samples": float(samples),
            "face_hits": float(part.get("face_hits") or 0),
            "hand_hits": float(part.get("hand_hits") or 0),
            "pose_hits": float(part.get("pose_hits") or 0),
            "hand_fraction": round(float(part.get("hand_fraction") or 0.0), 3),
            "pose_fraction": round(float(part.get("pose_fraction") or 0.0), 3),
        },
        "technical_severity": 0.0,
        "technical_severity_basis": "La presencia por sí sola no suma riesgo. El riesgo lo fija el movimiento dentro del plano.",
        "evidence": [],
    }
