import pytest

from app.utils import db_utils


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeAsyncClient:
    last_post = None

    def __init__(self, response):
        self.response = response

    def __call__(self, *args, **kwargs):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, data=None, timeout=None):
        FakeAsyncClient.last_post = {"url": url, "data": data}
        return self.response


def patch_client(monkeypatch, status, payload):
    fake = FakeAsyncClient(FakeResponse(status, payload))
    monkeypatch.setattr(db_utils.httpx, "AsyncClient", fake)
    return fake


async def test_sql_query_success_sends_secret_and_query(monkeypatch):
    patch_client(monkeypatch, 200, {"data": [{"a": 1}], "count": 1})
    result = await db_utils.sql_query("SELECT 1")
    assert result == {"status": 200, "sql_data": {"data": [{"a": 1}], "count": 1}}
    assert FakeAsyncClient.last_post["url"] == "https://shop.test/db_bridge.php"
    assert FakeAsyncClient.last_post["data"] == {"secret": "bridge-secret", "query": "SELECT 1"}


async def test_sql_query_raises_on_http_error(monkeypatch):
    patch_client(monkeypatch, 500, {})
    with pytest.raises(RuntimeError, match="status code 500"):
        await db_utils.sql_query("SELECT 1")


async def test_sql_query_raises_on_sql_error(monkeypatch):
    patch_client(monkeypatch, 200, {"error": "syntax error"})
    with pytest.raises(RuntimeError, match="syntax error"):
        await db_utils.sql_query("SELEC 1")


async def test_get_product_id_found(fake_db):
    fake_db.on("FROM oc_product", data=[{"product_id": 42}])
    assert await db_utils.get_product_id("SKU1") == 42
    assert "WHERE sku = 'SKU1'" in fake_db.queries[0]


async def test_get_product_id_not_found(fake_db):
    assert await db_utils.get_product_id("missing") is None


async def test_get_product_image(fake_db):
    fake_db.on("SELECT image", data=[{"image": "catalog/a.png"}])
    assert await db_utils.get_product_image(3) == "catalog/a.png"


async def test_get_product_image_missing(fake_db):
    assert await db_utils.get_product_image(3) is None
