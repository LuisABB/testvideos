"""Fotos de la ficha de un solo enlace de producto.

Se queda con la galería y las variantes de esa ficha. Descarta logotipos,
iconos, banners, miniaturas de otros productos y pares jpg/webp o tamaños
duplicados. No recorre el resto del sitio.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

import cv2
import httpx
import numpy as np

from app.config import get_settings

MAX_HTML_BYTES = 2_500_000
MAX_TIKTOK_HTML_BYTES = 8_000_000
MAX_IMAGE_BYTES = 8_000_000
MAX_PHOTOS = 40
FETCH_TIMEOUT = 20.0
USER_AGENT = "Mozilla/5.0 (compatible; MarcoProductFetch/1.0; +local)"
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_TIKTOK_SCRIPT = re.compile(
    r'<script[^>]*\bid=["\'](?:__MODERN_ROUTER_DATA__|__MODERN_SSR_DATA__)["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)

_SIZE_SUFFIX = re.compile(r"-(\d+)x(\d+)(?=\.(?:jpe?g|png|webp|gif|avif)$)", re.I)
_IMAGE_EXT = re.compile(r"\.(?:jpe?g|png|webp|gif|avif)(?:$|\?)", re.I)
_NOISE = re.compile(
    r"(?:^|[/_-])(?:logo|icon|favicon|sprite|avatar|banner|placeholder|cropped-mini|"
    r"apple-touch|mstile|badge|payment|visa|mastercard|paypal)(?:$|[/_.=-])",
    re.I,
)
_GALLERY_HINT = re.compile(
    r"(?:woocommerce-product-gallery|product-gallery|product__gallery|pdp-gallery|"
    r"rcm-gal|rcm-thumbs|(?:^|[\s_-])(?:gal|thumbs|slides)(?:$|[\s_-]))",
    re.I,
)
_RELATED_HINT = re.compile(
    r"(?:related|upsell|cross-sell|combina|recommend|also-bought|similar-product|"
    r"product-card|products-grid)",
    re.I,
)
_SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe"}


class ProductPageError(ValueError):
    """El enlace no se pudo leer o no trajo fotos de la ficha."""


def gallery_dir(gallery_id: str) -> Path:
    root = (get_settings().data_dir / "product_galleries").resolve()
    path = (root / gallery_id).resolve()
    if path != root and root not in path.parents:
        raise ProductPageError("Identificador de galería no válido.")
    return path


_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _host_is_public(hostname: str) -> bool:
    host = hostname.strip("[]").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ProductPageError("No se pudo resolver el dominio del enlace.") from exc
    if not infos:
        raise ProductPageError("No se pudo resolver el dominio del enlace.")
    for info in infos:
        raw = info[4][0]
        try:
            address = ipaddress.ip_address(raw)
        except ValueError:
            return False
        if address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified:
            return False
        if any(address in network for network in _BLOCKED_NETWORKS):
            return False
    return True


def validate_product_url(url: str) -> str:
    text = (url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ProductPageError("Pega un enlace http o https de la ficha del producto.")
    if parsed.username or parsed.password:
        raise ProductPageError("El enlace no puede llevar usuario ni contraseña.")
    host = parsed.hostname or ""
    if not _host_is_public(host):
        raise ProductPageError("Ese enlace apunta a una red local. Usa la ficha pública del producto.")
    cleaned = urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))
    return cleaned


def _assert_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ProductPageError("El sitio redirigió a un enlace que no se puede abrir.")
    if not _host_is_public(parsed.hostname):
        raise ProductPageError("El sitio redirigió a una red local. No se descargó nada.")


def is_tiktok_shop_url(url: str) -> bool:
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    if not host:
        return False
    if host in {"vt.tiktok.com", "vm.tiktok.com"}:
        return True
    if host == "tiktok.com" or host.endswith(".tiktok.com"):
        if host == "shop.tiktok.com" or host.startswith("shop."):
            return True
        if "/view/product/" in path or path.rstrip("/").endswith("/view/product"):
            return True
        if "/shop/" in path or "/pdp/" in path:
            return True
    return False


def _looks_like_tiktok_shop_html(html: str) -> bool:
    text = html or ""
    return "__MODERN_ROUTER_DATA__" in text or "__MODERN_SSR_DATA__" in text


def _tiktok_security_wall(html: str) -> bool:
    sample = (html or "")[:12_000].lower()
    return "security check" in sample and ("captcha" in sample or "verify to continue" in sample)


def _tiktokish_host(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return (
        is_tiktok_shop_url(url)
        or "tiktok" in host
        or host.endswith("ibyteimg.com")
        or "tiktokcdn" in host
    )


def _request_headers(url: str, *, image: bool = False) -> dict[str, str]:
    if not _tiktokish_host(url):
        return {"User-Agent": USER_AGENT}
    headers = {
        "User-Agent": BROWSER_USER_AGENT,
        "Accept-Language": "es-MX,es;q=0.9,en;q=0.8",
        "Referer": "https://www.tiktok.com/",
    }
    if image:
        headers["Accept"] = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
    else:
        headers["Accept"] = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    return headers


def fetch_html(url: str) -> tuple[str, str]:
    safe = validate_product_url(url)
    limit = MAX_TIKTOK_HTML_BYTES if is_tiktok_shop_url(safe) else MAX_HTML_BYTES
    try:
        with httpx.Client(follow_redirects=True, timeout=FETCH_TIMEOUT, headers=_request_headers(safe)) as client:
            response = client.get(safe)
    except httpx.HTTPError as exc:
        raise ProductPageError("No se pudo abrir la ficha del producto. Revisa el enlace e inténtalo de nuevo.") from exc
    _assert_public_url(str(response.url))
    if is_tiktok_shop_url(str(response.url)):
        limit = MAX_TIKTOK_HTML_BYTES
    if response.status_code >= 400:
        raise ProductPageError(f"La ficha respondió HTTP {response.status_code}. No se inventan fotos.")
    content_type = (response.headers.get("content-type") or "").lower()
    if "html" not in content_type and "xml" not in content_type and content_type:
        raise ProductPageError("El enlace no devolvió una página de producto.")
    body = response.content[: limit + 1]
    if len(body) > limit:
        raise ProductPageError("La página es demasiado grande para leer la galería.")
    html = body.decode(response.encoding or "utf-8", errors="replace")
    return html, str(response.url)


def _abs(url: str, base: str) -> str | None:
    text = (url or "").strip()
    if not text or text.startswith("data:") or text.startswith("javascript:"):
        return None
    joined = urljoin(base, text)
    parsed = urlparse(joined)
    if parsed.scheme not in {"http", "https"}:
        return None
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", parsed.query, ""))


def _canonical_key(url: str) -> str:
    parsed = urlparse(url)
    path = _SIZE_SUFFIX.sub("", parsed.path)
    stem = re.sub(r"\.(?:jpe?g|png|webp|gif|avif)$", "", path, flags=re.I)
    return f"{parsed.netloc.lower()}{stem.lower()}"


def _score_url(url: str) -> tuple[int, int, int]:
    parsed = urlparse(url)
    path = parsed.path.lower()
    size = _SIZE_SUFFIX.search(path)
    pixels = int(size.group(1)) * int(size.group(2)) if size else 10_000_000
    webp_penalty = 0 if path.endswith(".webp") else 1
    query_penalty = 0 if parsed.query else 1
    return (pixels, webp_penalty, query_penalty)


def _is_noise(url: str) -> bool:
    path = urlparse(url).path
    name = path.rsplit("/", 1)[-1]
    if _NOISE.search(path) or _NOISE.search(name):
        return True
    size = _SIZE_SUFFIX.search(path)
    if size and int(size.group(1)) <= 180 and int(size.group(2)) <= 180:
        return True
    if not _IMAGE_EXT.search(path) and "uploads" not in path and "image" not in path:
        return False
    return False


class _GalleryParser(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.gallery: list[str] = []
        self.json_ld: list[str] = []
        self.og_image: str | None = None
        self._stack: list[tuple[str, str]] = []
        self._in_ld = False
        self._ld_chunks: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = {key.lower(): (value or "") for key, value in attrs}
        classes = data.get("class", "")
        ident = data.get("id", "")
        marker = f"{classes} {ident}"
        self._stack.append((tag, marker))
        if tag in _SKIP_TAGS and not (tag == "script" and data.get("type", "").lower() == "application/ld+json"):
            self._skip += 1
        if tag == "script" and data.get("type", "").lower() == "application/ld+json":
            self._in_ld = True
            self._ld_chunks = []
        if tag == "meta":
            prop = (data.get("property") or data.get("name") or "").lower()
            if prop in {"og:image", "og:image:url"} and data.get("content"):
                self.og_image = data["content"]
        if self._skip:
            return
        in_gallery = self._in_gallery()
        in_related = self._in_related()
        candidates = [
            data.get("data-large_image"),
            data.get("data-large-image"),
            data.get("data-zoom-image"),
            data.get("data-src"),
            data.get("data-thumb"),
            data.get("src"),
        ]
        srcset = data.get("srcset") or data.get("data-srcset") or ""
        if srcset:
            candidates.append(srcset.split(",")[0].strip().split(" ")[0])
        if in_gallery and not in_related:
            for item in candidates:
                absolute = _abs(item or "", self.base)
                if absolute:
                    self.gallery.append(absolute)
        if tag == "a" and in_gallery and not in_related:
            href = _abs(data.get("href") or "", self.base)
            if href and _IMAGE_EXT.search(urlparse(href).path):
                self.gallery.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_ld:
            self.json_ld.append("".join(self._ld_chunks))
            self._in_ld = False
            self._ld_chunks = []
        if tag in _SKIP_TAGS and self._skip and not (tag == "script" and self._in_ld):
            self._skip = max(0, self._skip - 1)
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                del self._stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_ld:
            self._ld_chunks.append(data)

    def _in_gallery(self) -> bool:
        return any(_GALLERY_HINT.search(marker) for _tag, marker in self._stack)

    def _in_related(self) -> bool:
        return any(_RELATED_HINT.search(marker) for _tag, marker in self._stack)


def _walk_json(node) -> list:
    found = []
    if isinstance(node, dict):
        found.append(node)
        for value in node.values():
            found.extend(_walk_json(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_json(item))
    return found


def _json_ld_images(blocks: list[str], base: str) -> list[str]:
    urls: list[str] = []
    for raw in blocks:
        text = raw.strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            continue
        for node in _walk_json(payload):
            types = node.get("@type")
            labels = types if isinstance(types, list) else [types]
            if not any(str(label).lower() == "product" for label in labels if label):
                continue
            images = node.get("image") or node.get("images") or []
            if isinstance(images, str):
                images = [images]
            if isinstance(images, dict):
                images = [images.get("url") or images.get("contentUrl") or ""]
            for item in images:
                if isinstance(item, dict):
                    item = item.get("url") or item.get("contentUrl") or ""
                absolute = _abs(str(item), base)
                if absolute:
                    urls.append(absolute)
    return urls


def dedupe_product_images(urls: list[str]) -> list[str]:
    best: dict[str, str] = {}
    order: list[str] = []
    for url in urls:
        if not url or _is_noise(url):
            continue
        key = _canonical_key(url)
        current = best.get(key)
        if current is None:
            best[key] = url
            order.append(key)
            continue
        if _score_url(url) > _score_url(current):
            best[key] = url
    return [best[key] for key in order][:MAX_PHOTOS]


def extract_product_images(html: str, page_url: str) -> list[str]:
    parser = _GalleryParser(page_url)
    parser.feed(html or "")
    parser.close()
    gallery = dedupe_product_images(parser.gallery)
    json_images = dedupe_product_images(_json_ld_images(parser.json_ld, page_url))
    if gallery and json_images:
        # La galería visible manda; JSON-LD completa variantes que la galería no pintó.
        merged = dedupe_product_images(gallery + json_images)
        return merged
    if gallery:
        return gallery
    if json_images:
        return json_images
    if parser.og_image:
        absolute = _abs(parser.og_image, page_url)
        if absolute and not _is_noise(absolute):
            return [absolute]
    return []


def _parse_json_payload(raw: str):
    text = (raw or "").strip()
    if not text:
        return None
    if text[0] not in "{[":
        brace = text.find("{")
        bracket = text.find("[")
        starts = [index for index in (brace, bracket) if index >= 0]
        if not starts:
            return None
        text = text[min(starts) :]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _maybe_nested_json(value):
    if isinstance(value, str):
        stripped = value.strip()
        if stripped[:1] in "{[":
            parsed = _parse_json_payload(stripped)
            if parsed is not None:
                return parsed
    return value


def _image_urls(node) -> tuple[str, list[str]]:
    if isinstance(node, str):
        return "", [node] if node.strip() else []
    if not isinstance(node, dict):
        return "", []
    uri = str(node.get("uri") or node.get("thumb_uri") or "").strip()
    urls: list[str] = []
    for key in ("url_list", "thumb_url_list"):
        raw = node.get(key) or []
        if isinstance(raw, str):
            raw = [raw]
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    urls.append(item.strip())
                elif isinstance(item, dict):
                    nested_uri, nested_urls = _image_urls(item)
                    if nested_uri and not uri:
                        uri = nested_uri
                    urls.extend(nested_urls)
    for key in ("url", "thumb_url"):
        extra = node.get(key)
        if isinstance(extra, str) and extra.strip():
            urls.append(extra.strip())
    seen: set[str] = set()
    unique = []
    for item in urls:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return uri, unique


def _product_info_from_node(node) -> dict | None:
    if not isinstance(node, dict):
        return None
    images = node.get("images")
    sale_props = node.get("sale_props")
    base = node.get("product_base") if isinstance(node.get("product_base"), dict) else {}
    if not isinstance(images, list):
        images = base.get("images") if isinstance(base, dict) else None
    if not isinstance(sale_props, list):
        sale_props = base.get("sale_props") if isinstance(base, dict) else None
    if isinstance(images, list) and images and isinstance(sale_props, list):
        return {"images": images, "sale_props": sale_props}
    if isinstance(images, list) and images and "sale_props" in node:
        return {"images": images, "sale_props": sale_props or []}
    return None


def _walk_tiktok_nodes(node) -> list:
    found = []
    node = _maybe_nested_json(node)
    if isinstance(node, dict):
        found.append(node)
        info = node.get("product_info")
        if info is not None:
            found.extend(_walk_tiktok_nodes(info))
        for value in node.values():
            found.extend(_walk_tiktok_nodes(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_tiktok_nodes(item))
    return found


def _tiktok_payloads(html: str) -> list:
    payloads = []
    for raw in _TIKTOK_SCRIPT.findall(html or ""):
        parsed = _parse_json_payload(raw)
        if parsed is not None:
            payloads.append(parsed)
    return payloads


def _best_product_info(payloads: list) -> dict | None:
    best = None
    best_count = 0
    for payload in payloads:
        for node in _walk_tiktok_nodes(payload):
            info = _product_info_from_node(node)
            if not info:
                continue
            count = len(info.get("images") or [])
            if count > best_count:
                best = info
                best_count = count
    return best


def _photo_key(uri: str, urls: list[str]) -> str:
    if uri:
        return f"uri:{uri}"
    if urls:
        return f"url:{_canonical_key(urls[0])}"
    return ""


def extract_tiktok_shop_photos(html: str, page_url: str) -> list[dict]:
    """Lee galería y variantes del JSON embebido de una ficha de TikTok Shop."""
    info = _best_product_info(_tiktok_payloads(html))
    if not info:
        return []
    photos: list[dict] = []
    index_by_key: dict[str, int] = {}

    def add_photo(node, label: str = "") -> None:
        uri, raw_urls = _image_urls(node)
        urls = []
        for item in raw_urls:
            absolute = _abs(item, page_url)
            if absolute:
                urls.append(absolute)
        if not urls:
            return
        key = _photo_key(uri, urls)
        if not key:
            return
        current = index_by_key.get(key)
        if current is None:
            index_by_key[key] = len(photos)
            photos.append({"urls": urls, "uri": uri, "label": label})
            return
        if label and not photos[current]["label"]:
            photos[current]["label"] = label
        elif label and photos[current]["label"] and label not in photos[current]["label"]:
            photos[current]["label"] = f"{photos[current]['label']} / {label}"

    for item in info.get("images") or []:
        add_photo(item)
    for prop in info.get("sale_props") or []:
        if not isinstance(prop, dict):
            continue
        for value in prop.get("sale_prop_values") or []:
            if not isinstance(value, dict):
                continue
            image = value.get("image")
            if not image:
                continue
            name = str(value.get("prop_value") or value.get("prop_value_name") or "").strip()
            add_photo(image, name)
    return photos[:MAX_PHOTOS]


def extract_gallery_photos(html: str, page_url: str, source_url: str = "") -> list[dict]:
    if (
        is_tiktok_shop_url(source_url)
        or is_tiktok_shop_url(page_url)
        or _looks_like_tiktok_shop_html(html)
    ):
        found = extract_tiktok_shop_photos(html, page_url)
        if found:
            return found
    return [{"urls": [url], "uri": "", "label": ""} for url in extract_product_images(html, page_url)]


def _decode_image(payload: bytes) -> np.ndarray | None:
    array = np.frombuffer(payload, dtype=np.uint8)
    image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    return image


def download_image(url: str) -> bytes:
    _assert_public_url(url)
    try:
        with httpx.Client(
            follow_redirects=True, timeout=FETCH_TIMEOUT, headers=_request_headers(url, image=True)
        ) as client:
            response = client.get(url)
    except httpx.HTTPError as exc:
        raise ProductPageError("No se pudo descargar una foto de la ficha.") from exc
    _assert_public_url(str(response.url))
    if response.status_code >= 400:
        raise ProductPageError(f"Una foto de la ficha respondió HTTP {response.status_code}.")
    payload = response.content
    if len(payload) > MAX_IMAGE_BYTES:
        raise ProductPageError("Una foto de la ficha supera el tamaño permitido.")
    if _decode_image(payload) is None:
        raise ProductPageError("Un archivo de la ficha no es una imagen legible.")
    return payload


def download_first_image(urls: list[str]) -> tuple[bytes, str]:
    last_error: ProductPageError | None = None
    for url in urls:
        try:
            return download_image(url), url
        except ProductPageError as exc:
            last_error = exc
            continue
    if last_error:
        raise last_error
    raise ProductPageError("No se pudo descargar una foto de la ficha.")


def _save_preview(payload: bytes, dest: Path) -> tuple[int, int]:
    image = _decode_image(payload)
    if image is None:
        raise ProductPageError("No se pudo leer una foto de la ficha.")
    height, width = image.shape[:2]
    preview = image
    if width > 720:
        scale = 720 / width
        preview = cv2.resize(image, (720, max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(dest), preview, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
    return width, height


def cache_gallery(url: str, html: str | None = None, page_url: str | None = None) -> dict:
    if html is None:
        html, page_url = fetch_html(url)
    else:
        page_url = page_url or url
        validate_product_url(url)
    photos_found = extract_gallery_photos(html, page_url or url, source_url=url)
    if not photos_found:
        if (
            is_tiktok_shop_url(url) or is_tiktok_shop_url(page_url or "") or _looks_like_tiktok_shop_html(html)
        ) and _tiktok_security_wall(html):
            raise ProductPageError(
                "TikTok Shop pidió una verificación de seguridad y no entregó la ficha. "
                "Abre el enlace en el navegador o sube las fotos de tu publicación."
            )
        raise ProductPageError("No se encontraron fotos de la ficha en ese enlace.")
    gallery_id = hashlib.sha256((page_url or url).encode("utf-8")).hexdigest()[:16]
    folder = gallery_dir(gallery_id)
    folder.mkdir(parents=True, exist_ok=True)
    photos = []
    for index, item in enumerate(photos_found, start=1):
        photo_id = f"ref{index:02d}"
        original = folder / f"{photo_id}.bin"
        preview = folder / f"{photo_id}.jpg"
        try:
            payload, image_url = download_first_image(item.get("urls") or [])
        except ProductPageError:
            continue
        original.write_bytes(payload)
        width, height = _save_preview(payload, preview)
        photo = {
            "id": photo_id,
            "source_url": image_url,
            "preview_url": f"/api/product-galleries/{gallery_id}/{photo_id}.jpg",
            "width": width,
            "height": height,
            "selected": True,
        }
        label = str(item.get("label") or "").strip()
        if label:
            photo["label"] = label
        photos.append(photo)
    if not photos:
        raise ProductPageError("Las fotos de la ficha no se pudieron descargar.")
    meta = {
        "gallery_id": gallery_id,
        "product_url": page_url or url,
        "photos": photos,
    }
    (folder / "gallery.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def load_gallery(gallery_id: str) -> dict:
    path = gallery_dir(gallery_id) / "gallery.json"
    if not path.is_file():
        raise ProductPageError("No está esa galería. Vuelve a cargar el enlace del producto.")
    return json.loads(path.read_text(encoding="utf-8"))


def cache_uploaded_photos(files: list[tuple[str, bytes]]) -> dict:
    """Guarda fotos que el usuario sube de su ficha. Quedan como galería local."""
    if not files:
        raise ProductPageError("Sube al menos una foto de la ficha.")
    if len(files) > MAX_PHOTOS:
        raise ProductPageError(f"Puedes subir hasta {MAX_PHOTOS} fotos de la ficha.")
    gallery_id = hashlib.sha256(os_urandom_id()).hexdigest()[:16]
    folder = gallery_dir(gallery_id)
    folder.mkdir(parents=True, exist_ok=True)
    photos = []
    for index, (filename, payload) in enumerate(files, start=1):
        if not payload:
            continue
        if len(payload) > MAX_IMAGE_BYTES:
            raise ProductPageError("Una foto supera el tamaño permitido.")
        if _decode_image(payload) is None:
            raise ProductPageError("Uno de los archivos no es una imagen legible.")
        photo_id = f"up{index:02d}"
        original = folder / f"{photo_id}.bin"
        preview = folder / f"{photo_id}.jpg"
        original.write_bytes(payload)
        width, height = _save_preview(payload, preview)
        safe_name = Path(filename or f"{photo_id}.jpg").name
        photos.append(
            {
                "id": photo_id,
                "source_url": f"upload://{safe_name}",
                "preview_url": f"/api/product-galleries/{gallery_id}/{photo_id}.jpg",
                "width": width,
                "height": height,
                "selected": True,
            }
        )
    if not photos:
        raise ProductPageError("No se pudo leer ninguna foto subida.")
    meta = {
        "gallery_id": gallery_id,
        "product_url": "",
        "source": "upload",
        "photos": photos,
    }
    (folder / "gallery.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def os_urandom_id() -> bytes:
    import uuid

    return uuid.uuid4().bytes


def selected_photo_paths(gallery_id: str, selected_ids: list[str] | None) -> list[tuple[str, Path, str]]:
    meta = load_gallery(gallery_id)
    wanted = set(selected_ids or [item["id"] for item in meta["photos"]])
    chosen = []
    folder = gallery_dir(gallery_id)
    for item in meta["photos"]:
        if item["id"] not in wanted:
            continue
        preview = folder / f"{item['id']}.jpg"
        original = folder / f"{item['id']}.bin"
        path = preview if preview.is_file() else original
        if path.is_file():
            chosen.append((item["id"], path, item["source_url"], str(item.get("label") or "")))
    if not chosen:
        raise ProductPageError("No quedó ninguna foto de referencia seleccionada.")
    return chosen
