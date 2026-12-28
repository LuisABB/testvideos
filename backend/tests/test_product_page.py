from pathlib import Path

import pytest

from app.product_page import (
    ProductPageError,
    extract_product_images,
    fetch_html,
    validate_product_url,
)

FIXTURE = Path(__file__).parent / "fixtures" / "woocommerce_product.html"
PAGE = "https://tienda.example/producto/modelo/"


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


def test_product_photos_endpoint_handles_fetch_errors(client, monkeypatch):
    def fail(_url):
        raise ProductPageError("No se pudo abrir la ficha del producto. Revisa el enlace e inténtalo de nuevo.")

    monkeypatch.setattr("app.product_page.cache_gallery", fail)
    response = client.post("/api/product-photos", json={"url": "https://tienda.example/producto/modelo/"})
    assert response.status_code == 422
    assert "ficha" in response.json()["detail"].lower()
    empty = client.post("/api/product-photos", json={"url": ""})
    assert empty.status_code == 422
