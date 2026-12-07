import httpx

from app.utils import image_sync
from app.utils.image_sync import get_oc_image_path


def test_get_oc_image_path():
    assert get_oc_image_path("/files/tv.png") == "catalog/erp_sync/tv.png"
    assert get_oc_image_path("https://x.com/a/b.jpg?w=100") == "catalog/erp_sync/b.jpg"
    assert get_oc_image_path("") is None
    assert get_oc_image_path(None) is None


def install_transport(monkeypatch, handler):
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(image_sync.httpx, "AsyncClient", factory)


async def test_sync_image_relative_path_uses_erp_auth(monkeypatch):
    seen = {}

    def handler(request):
        if request.method == "GET":
            seen["url"] = str(request.url)
            seen["auth"] = request.headers.get("authorization")
            return httpx.Response(200, content=b"imgbytes")
        seen["upload"] = request.content
        return httpx.Response(200, json={"status": "success"})

    install_transport(monkeypatch, handler)
    result = await image_sync.sync_image("/files/tv.png")
    assert result == "catalog/erp_sync/tv.png"
    assert seen["url"] == "https://erp.test/files/tv.png"
    assert seen["auth"].startswith("Basic ")
    assert b"imgbytes" in seen["upload"]


async def test_sync_image_external_url_no_auth(monkeypatch):
    seen = {}

    def handler(request):
        if request.method == "GET":
            seen["auth"] = request.headers.get("authorization")
            return httpx.Response(200, content=b"x")
        return httpx.Response(200, json={"status": "success"})

    install_transport(monkeypatch, handler)
    assert await image_sync.sync_image("https://cdn.test/p.jpg") == "catalog/erp_sync/p.jpg"
    assert seen["auth"] is None


async def test_sync_image_download_failure_returns_none(monkeypatch):
    install_transport(monkeypatch, lambda r: httpx.Response(404))
    assert await image_sync.sync_image("/files/tv.png") is None


async def test_sync_image_bridge_error_returns_none(monkeypatch):
    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, content=b"x")
        return httpx.Response(200, json={"error": "no write permission"})

    install_transport(monkeypatch, handler)
    assert await image_sync.sync_image("/files/tv.png") is None


async def test_sync_image_empty_path():
    assert await image_sync.sync_image("") is None
