from pathlib import Path

import pytest

import cv2
import numpy as np

from app.product_page import (
    BROWSER_USER_AGENT,
    ProductPageError,
    cache_gallery,
    cache_uploaded_photos,
    extract_gallery_photos,
    extract_product_images,
    extract_tiktok_shop_photos,
    fetch_html,
    is_tiktok_shop_url,
    selected_photo_paths,
    validate_product_url,
)

FIXTURE = Path(__file__).parent / "fixtures" / "woocommerce_product.html"
TIKTOK_FIXTURE = Path(__file__).parent / "fixtures" / "tiktok_shop_product.html"
PAGE = "https://tienda.example/producto/modelo/"
TIKTOK_SHORT = "https://vt.tiktok.com/ZS9mhEcHQEsGG-IkBhq/"
TIKTOK_PAGE = "https://www.tiktok.com/view/product/1731984608417056010"


def test_woocommerce_gallery_keeps_product_photos_and_drops_noise():
    html = FIXTURE.read_text(encoding="utf-8")
    urls = extract_product_images(html, PAGE)
    joined = " ".join(urls)
    assert any(url.endswith("galeria1.jpg") for url in urls)
    assert any(url.endswith("galeria2.jpg") for url in urls)
    assert any(url.endswith("variante-azul.jpg") for url in urls)
    assert any(url.endswith("portada.png") for url in urls)
    assert "cropped-mini" not in joined
    assert "logo-tienda" not in joined
    assert "banner-envio" not in joined
    assert "portada-otro-modelo" not in joined
    assert "combo-relacionado" not in joined
    assert not any(url.endswith(".webp") for url in urls)
    assert not any("-150x150" in url or "-300x300" in url for url in urls)
    assert len(urls) == len(set(urls))


def test_related_only_page_does_not_invent_gallery():
    html = """
    <html><body>
      <img src="https://tienda.example/logo.png" />
      <section class="related products">
        <img src="https://tienda.example/wp-content/uploads/otro.jpg" />
      </section>
    </body></html>
    """
    assert extract_product_images(html, PAGE) == []


def test_rejects_local_and_invalid_urls():
    with pytest.raises(ProductPageError):
        validate_product_url("ftp://tienda.example/producto")
    with pytest.raises(ProductPageError):
        validate_product_url("http://127.0.0.1/producto")
    with pytest.raises(ProductPageError):
        validate_product_url("https://localhost/producto")
    with pytest.raises(ProductPageError):
        validate_product_url("http://192.168.1.20/producto")


def test_fetch_error_is_clean(monkeypatch):
    class Boom:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            raise __import__("httpx").ConnectError("sin red")

    monkeypatch.setattr("app.product_page.httpx.Client", lambda **kwargs: Boom())
    monkeypatch.setattr("app.product_page._host_is_public", lambda host: True)
    with pytest.raises(ProductPageError, match="No se pudo abrir"):
        fetch_html("https://tienda.example/producto/modelo/")


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    image = np.zeros((80, 80, 3), dtype=np.uint8)
    image[:] = color
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    return encoded.tobytes()


def test_uploaded_photos_are_cached_like_a_gallery(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    from app.config import get_settings

    get_settings.cache_clear()
    gallery = cache_uploaded_photos([("fila.png", _png_bytes((20, 180, 220)))])
    assert gallery["source"] == "upload"
    assert [item["id"] for item in gallery["photos"]] == ["up01"]
    paths = selected_photo_paths(gallery["gallery_id"], ["up01"])
    assert len(paths) == 1
    assert paths[0][0] == "up01"
    try:
        cache_uploaded_photos([("oro.png", _png_bytes((20, 180, 220))), ("plata.png", _png_bytes((190, 190, 195)))])
        raise AssertionError("debía rechazar más de una imagen")
    except Exception as exc:
        assert "sola imagen" in str(exc)
    get_settings.cache_clear()


def test_upload_endpoint_and_analyze_accept_listing_photos(client, tmp_path: Path):
    first = client.post(
        "/api/product-uploads",
        files=[
            ("files", ("fila.png", _png_bytes((20, 180, 220)), "image/png")),
        ],
    )
    assert first.status_code == 200, first.text
    gallery = first.json()
    assert gallery["photos"]
    preview = client.get(gallery["photos"][0]["preview_url"])
    assert preview.status_code == 200
    empty = client.post("/api/product-uploads", files=[("files", ("nota.txt", b"no soy foto", "text/plain"))])
    assert empty.status_code == 422
    two = client.post(
        "/api/product-uploads",
        files=[
            ("files", ("a.png", _png_bytes((20, 180, 220)), "image/png")),
            ("files", ("b.png", _png_bytes((190, 190, 195)), "image/png")),
        ],
    )
    assert two.status_code == 422
    assert "sola imagen" in two.text


def _jpeg_bytes(color: tuple[int, int, int] = (30, 90, 160)) -> bytes:
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    image[:] = color
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    return encoded.tobytes()


def _webp_bytes(color: tuple[int, int, int] = (30, 90, 160)) -> bytes:
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    image[:] = color
    ok, encoded = cv2.imencode(".webp", image)
    if not ok:
        return _jpeg_bytes(color)
    return encoded.tobytes()


def test_tiktok_shop_urls_are_recognized():
    assert is_tiktok_shop_url(TIKTOK_SHORT)
    assert is_tiktok_shop_url(TIKTOK_PAGE)
    assert is_tiktok_shop_url("https://shop.tiktok.com/mx/pdp/1731984608417056010")
    assert is_tiktok_shop_url("https://www.tiktok.com/shop/pdp/reloj/1731984608417056010")
    assert is_tiktok_shop_url("https://vm.tiktok.com/ZMabcdef/")
    assert not is_tiktok_shop_url("https://www.tiktok.com/@tienda/video/123")
    assert not is_tiktok_shop_url(PAGE)


def test_tiktok_fixture_extracts_gallery_and_variant_photos():
    html = TIKTOK_FIXTURE.read_text(encoding="utf-8")
    photos = extract_tiktok_shop_photos(html, TIKTOK_PAGE)
    labels = [item["label"] for item in photos if item["label"]]
    uris = [item["uri"] for item in photos]
    assert len(photos) == 13
    assert len(uris) == len(set(uris))
    assert uris[0] == "tos-useast5-i-fixture/galeria-01"
    assert "tos-useast5-i-fixture/galeria-09" in uris
    assert labels == ["azul", "dorado", "negro", "plateado", "plateado negro"]
    azul = next(item for item in photos if item["uri"] == "tos-useast5-i-fixture/galeria-02")
    assert azul["label"] == "azul"
    assert len(azul["urls"]) == 2
    generic = extract_product_images(html, TIKTOK_PAGE)
    assert generic == ["https://p16-oec-va.ibyteimg.com/tos-useast5-i-fixture/cover-only.webp"]


def test_tiktok_gallery_falls_back_to_og_image_when_json_is_missing():
    html = """
    <html><head>
      <meta property="og:image" content="https://p16-oec-va.ibyteimg.com/cover.webp" />
      <script id="__MODERN_ROUTER_DATA__" type="application/json">{no es json</script>
    </head><body></body></html>
    """
    photos = extract_gallery_photos(html, TIKTOK_PAGE, source_url=TIKTOK_SHORT)
    assert [item["urls"][0] for item in photos] == ["https://p16-oec-va.ibyteimg.com/cover.webp"]
    assert photos[0]["label"] == ""


def test_tiktok_recursive_search_finds_moved_product_info():
    html = """
    <html><head>
      <script id="__MODERN_SSR_DATA__" type="application/json">
      {"deep": {"wrap": {"product_info": "{\\"images\\": [{\\"uri\\": \\"u1\\", \\"url_list\\": [\\"https://cdn.example/a.webp\\"]}], \\"sale_props\\": [{\\"sale_prop_values\\": [{\\"prop_value\\": \\"dorado\\", \\"image\\": {\\"uri\\": \\"u2\\", \\"url_list\\": [\\"https://cdn.example/b.webp\\"]}}]}]}"}}}
      </script>
    </head></html>
    """
    photos = extract_tiktok_shop_photos(html, TIKTOK_PAGE)
    assert [item["uri"] for item in photos] == ["u1", "u2"]
    assert photos[1]["label"] == "dorado"


def test_woocommerce_gallery_path_stays_the_same():
    html = FIXTURE.read_text(encoding="utf-8")
    photos = extract_gallery_photos(html, PAGE, source_url=PAGE)
    urls = [item["urls"][0] for item in photos]
    assert urls == extract_product_images(html, PAGE)
    assert all(item["label"] == "" for item in photos)


def test_cache_gallery_downloads_tiktok_url_list_and_writes_jpeg(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setattr("app.product_page._host_is_public", lambda host: True)
    attempted: list[str] = []

    def fake_download(url: str) -> bytes:
        attempted.append(url)
        if "t=fail" in url:
            raise ProductPageError("Una foto de la ficha respondió HTTP 403.")
        return _webp_bytes()

    monkeypatch.setattr("app.product_page.download_image", fake_download)
    html = TIKTOK_FIXTURE.read_text(encoding="utf-8")
    gallery = cache_gallery(TIKTOK_SHORT, html=html, page_url=TIKTOK_PAGE)
    labels = [item.get("label") for item in gallery["photos"] if item.get("label")]
    assert len(gallery["photos"]) == 13
    assert labels == ["azul", "dorado", "negro", "plateado", "plateado negro"]
    assert any("t=fail" in url for url in attempted)
    assert any(url.endswith("dr=1") and "t=fail" not in url for url in attempted)
    preview = Path(tmp_path / "data" / "product_galleries" / gallery["gallery_id"] / "ref01.jpg")
    assert preview.is_file()
    assert preview.read_bytes()[:2] == b"\xff\xd8"
    get_settings.cache_clear()


def test_tiktok_fetch_uses_browser_user_agent(monkeypatch):
    seen = {}

    class FakeResponse:
        status_code = 200
        url = TIKTOK_PAGE
        encoding = "utf-8"
        headers = {"content-type": "text/html; charset=utf-8"}
        content = TIKTOK_FIXTURE.read_bytes()

    class FakeClient:
        def __init__(self, **kwargs):
            seen["headers"] = kwargs.get("headers") or {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            seen["url"] = url
            return FakeResponse()

    monkeypatch.setattr("app.product_page.httpx.Client", FakeClient)
    monkeypatch.setattr("app.product_page._host_is_public", lambda host: True)
    html, final = fetch_html(TIKTOK_SHORT)
    assert "__MODERN_ROUTER_DATA__" in html
    assert final == TIKTOK_PAGE
    assert seen["headers"]["User-Agent"] == BROWSER_USER_AGENT
    assert seen["url"] == TIKTOK_SHORT


def test_product_photos_endpoint_handles_fetch_errors(client, monkeypatch):
    def fail(_url):
        raise ProductPageError("No se pudo abrir la ficha del producto. Revisa el enlace e inténtalo de nuevo.")

    monkeypatch.setattr("app.product_page.cache_gallery", fail)
    response = client.post("/api/product-photos", json={"url": "https://tienda.example/producto/modelo/"})
    assert response.status_code == 422
    assert "ficha" in response.json()["detail"].lower()
    empty = client.post("/api/product-photos", json={"url": ""})
    assert empty.status_code == 422
