"""Casos de penalización Still Frame Content para Marco 2.1 experimental.

Los IDs de TikTok no son evidencia de carpeta. La correspondencia con MP4
locales se hace por hash y nombre de archivo. No se inventan vínculos.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from app.config import PROJECT_ROOT
from app.dataset_eval import EVAL_DIR
from app.version import DETECTOR_VERSION

EXPERIMENTAL_VERSION = "2.1.1-exp"
# Histórico: corridas IA multimodales previas se etiquetaron 2.1.0-exp en disco.
HASH_TO_OLD_NAME = {
    "7d682e55902ee2f31fc7cf83d358b0bb911313dd85a5e681934f01ec25a1e786": "3c1930145fea878691cfb314e0231450.mp4",
    "d98257a1c323ac40b71f85045573ed865210792492484e1de67e3c7c36697ea6": "3031474ffcb8e761b3508e76f27411b7.mp4",
    "007798d0e491cd30e218464bfc09a83241bf61d9834642ddad929200a6e73663": "c93a4d5d192db4eb6a15a165cbc73c42.mp4",
    "77c58e89152019150fece8b32404c758ecf898100de872eeeb2b6061896e3fd7": "75a3d967dc3ecf4c14dd754631ef641b.mp4",
    "32fad1cb191e96aa56d8a1f54d62905448e88a849d83954653e5129a9c5e956c": "247a11efd42dbe9af5241b624e6638ad.mp4",
}

# Avisos comunicados por el usuario (CDMX). El ID es de publicación, no de carpeta.
PENALTY_NOTICES = [
    {
        "fecha_cdmx": "2025-10-12",
        "producto": "CURREN 8445",
        "id_tiktok": "7696010953292303637",
        "descripcion_aviso": "Presentador y producto en imágenes fijas sobre fondo que no cambia",
        "probable_hasta_verificar": False,
    },
    {
        "fecha_cdmx": "2025-10-08",
        "producto": "CURREN 9079",
        "id_tiktok": "7694527491192540436",
        "descripcion_aviso": "Presentador y producto en imágenes fijas sobre fondo que no cambia",
        "probable_hasta_verificar": False,
    },
    {
        "fecha_cdmx": "2025-10-08",
        "producto": "Sin descripción",
        "id_tiktok": "7694173201353510165",
        "descripcion_aviso": "Presentador y producto en imágenes fijas sobre fondo que no cambia",
        "probable_hasta_verificar": True,
    },
    {
        "fecha_cdmx": "2025-10-06",
        "producto": "Sin descripción",
        "id_tiktok": "7693796420020620564",
        "descripcion_aviso": "Fotografías del producto a pantalla completa",
        "probable_hasta_verificar": True,
    },
    {
        "fecha_cdmx": "2025-09-24",
        "producto": "CURREN 8427",
        "id_tiktok": "7688988842359049492",
        "descripcion_aviso": "Imágenes estáticas",
        "probable_hasta_verificar": False,
    },
    {
        "fecha_cdmx": "2025-09-19",
        "producto": "CURREN 9068",
        "id_tiktok": "7687468644309208341",
        "descripcion_aviso": "Presentador y producto en imágenes fijas sobre fondo que no cambia",
        "probable_hasta_verificar": False,
    },
    {
        "fecha_cdmx": "2025-09-11",
        "producto": "CURREN 8106",
        "id_tiktok": "7684497442854718740",
        "descripcion_aviso": "Imágenes estáticas; apelación rechazada",
        "probable_hasta_verificar": False,
        "informe_local": "f67f80dbd3d7",
    },
]

COMMON_PENALTY = {
    "motivo": "Contenido con fotografías / Still Frame Content",
    "penalizacion_puntos": -4,
    "efectos": [
        "reducción de visibilidad",
        "retirada del producto vinculado al video",
        "sin posibilidad actual de apelación",
    ],
    "procedencia": "indicado por el usuario",
}


def file_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def probe_tags(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        payload = json.loads(result.stdout or "{}")
    except (OSError, json.JSONDecodeError):
        return {}
    return ((payload.get("format") or {}).get("tags")) or {}


def scan_false_files(false_dir: Path | None = None) -> dict[str, dict]:
    folder = false_dir or (PROJECT_ROOT / "FALSE" / "False")
    found: dict[str, dict] = {}
    if not folder.is_dir():
        return found
    for path in sorted(folder.glob("*.mp4")):
        digest = file_sha256(path)
        tags = probe_tags(path)
        found[path.stem] = {
            "archivo": path.name,
            "ruta_relativa": str(path.relative_to(PROJECT_ROOT)),
            "hash_archivo": digest,
            "nombre_anterior": HASH_TO_OLD_NAME.get(digest or ""),
            "vid_contenedor": tags.get("comment"),
            "vid_md5": tags.get("vid_md5"),
        }
    return found


def build_penalty_registry(false_dir: Path | None = None) -> dict:
    local = scan_false_files(false_dir)
    cases = []
    aliases = []
    for notice in PENALTY_NOTICES:
        tiktok_id = notice["id_tiktok"]
        match = local.get(tiktok_id)
        if match and match.get("hash_archivo"):
            nivel = "evidencia_parcial_documental" if notice.get("informe_local") else "afirmado_por_usuario"
            case = {
                **COMMON_PENALTY,
                **notice,
                "mp4_local": match["archivo"],
                "ruta_relativa": match["ruta_relativa"],
                "hash_archivo": match["hash_archivo"],
                "nombre_anterior": match.get("nombre_anterior"),
                "vid_contenedor": match.get("vid_contenedor"),
                "vid_md5": match.get("vid_md5"),
                "estado": "disponible",
                "nivel_evidencia": nivel,
                "confianza_etiqueta": nivel,
            }
            aliases.append(
                {
                    "id_tiktok": tiktok_id,
                    "archivo_actual": match["archivo"],
                    "nombre_anterior": match.get("nombre_anterior"),
                    "hash_archivo": match["hash_archivo"],
                    "vid_contenedor": match.get("vid_contenedor"),
                }
            )
        else:
            case = {
                **COMMON_PENALTY,
                **notice,
                "mp4_local": None,
                "ruta_relativa": None,
                "hash_archivo": None,
                "nombre_anterior": None,
                "vid_contenedor": None,
                "vid_md5": None,
                "estado": "sin_video_fuente",
                "nivel_evidencia": "sin_video_fuente",
                "confianza_etiqueta": "afirmado_por_usuario",
                "nota": (
                    "Hay un aviso de penalización indicado por el usuario, "
                    "pero no hay un MP4 local con ese ID ni un hash que lo vincule."
                ),
            }
        cases.append(case)
    available = sum(item["estado"] == "disponible" for item in cases)
    missing = sum(item["estado"] == "sin_video_fuente" for item in cases)
    return {
        "version_experimental": EXPERIMENTAL_VERSION,
        "detector_produccion": DETECTOR_VERSION,
        "nota": (
            "Siete publicaciones penalizadas. Cinco tienen MP4 local (nombre = ID TikTok, "
            "hash cruzado con el inventario anterior). Dos quedan sin video fuente. "
            "La carpeta FALSE no es la evidencia; el vínculo es el hash y el ID."
        ),
        "conteos": {
            "avisos": len(cases),
            "con_mp4_local": available,
            "sin_video_fuente": missing,
            "true_en_disco": len(list((PROJECT_ROOT / "TRUE" / "True").glob("*.mp4"))),
        },
        "casos": cases,
        "alias": aliases,
    }


def render_audit_markdown(registry: dict) -> str:
    lines = [
        "# Auditoría de IDs TikTok — Marco 2.1 experimental",
        "",
        registry["nota"],
        "",
        f"Detector de producción: {registry['detector_produccion']}. Versión experimental: {registry['version_experimental']}.",
        "",
        f"Avisos: {registry['conteos']['avisos']}. Con MP4: {registry['conteos']['con_mp4_local']}. Sin fuente: {registry['conteos']['sin_video_fuente']}. TRUE en disco: {registry['conteos']['true_en_disco']}.",
        "",
        "| Fecha CDMX | Producto | ID TikTok | MP4 local | Hash | Nombre anterior | Estado | Evidencia |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for case in registry["casos"]:
        digest = (case.get("hash_archivo") or "—")
        if digest != "—" and len(digest) > 16:
            digest = digest[:16] + "…"
        lines.append(
            f"| {case['fecha_cdmx']} | {case['producto']} | `{case['id_tiktok']}` | "
            f"{case.get('mp4_local') or '—'} | `{digest}` | {case.get('nombre_anterior') or '—'} | "
            f"{case['estado']} | {case['nivel_evidencia']} |"
        )
    lines.extend(
        [
            "",
            "## Sin video fuente",
            "",
        ]
    )
    missing = [case for case in registry["casos"] if case["estado"] == "sin_video_fuente"]
    if not missing:
        lines.append("Ninguno.")
    for case in missing:
        lines.append(f"- `{case['id_tiktok']}`: {case.get('nota')}")
    lines.extend(
        [
            "",
            "## Alias hash (no reescribe inventarios históricos)",
            "",
        ]
    )
    for alias in registry["alias"]:
        lines.append(
            f"- `{alias['id_tiktok']}` ↔ `{alias.get('nombre_anterior')}` ↔ `{alias['hash_archivo'][:16]}…`"
        )
    lines.append("")
    return "\n".join(lines)


def write_phase0(directory: Path | None = None) -> dict:
    target = directory or EVAL_DIR
    target.mkdir(parents=True, exist_ok=True)
    registry = build_penalty_registry()
    (target / "marco21_casos_penalizados.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (target / "marco21_alias_archivos.json").write_text(
        json.dumps(
            {
                "version_experimental": EXPERIMENTAL_VERSION,
                "alias": registry["alias"],
                "nota": "Mapa nombre_anterior ↔ id_tiktok ↔ hash. No modifica dataset_inventory.csv histórico.",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (target / "marco21_auditoria_ids.md").write_text(render_audit_markdown(registry), encoding="utf-8")
    return registry
