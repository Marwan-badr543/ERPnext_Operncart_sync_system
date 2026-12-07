import pytest
from fastapi.testclient import TestClient

from app.controller import endpoints

AUTH = {"Authorization": "test-secret-key"}
BODY = {"data": {"item_code": "SKU-1"}}


@pytest.fixture
def client():
    return TestClient(endpoints.app)


class FakeManager:
    result = {"pro_status": "added"}
    calls = []

    def __init__(self, payload):
        self.payload = payload

    async def add_product_main(self):
        FakeManager.calls.append(("add", self.payload))
        return FakeManager.result

    async def update_product_main(self):
        FakeManager.calls.append(("update", self.payload))

    async def delete_product_main(self):
        FakeManager.calls.append(("delete", self.payload))


class FakeUpdating:
    calls = []

    def __init__(self, item, payload):
        pass

    async def update_product_price(self, sku, price, price_list):
        FakeUpdating.calls.append(("price", sku, price, price_list))

    async def update_price_if_option(self, sku, price, price_list):
        FakeUpdating.calls.append(("option", sku, price, price_list))

    async def update_product_quantity(self, sku):
        FakeUpdating.calls.append(("qty", sku))


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    FakeManager.calls, FakeUpdating.calls = [], []
    FakeManager.result = {"pro_status": "added"}
    monkeypatch.setattr(endpoints, "MainManager", FakeManager)
    monkeypatch.setattr(endpoints, "ProductUpdating", FakeUpdating)


def test_root(client):
    assert client.get("/").json() == {"message": "test"}


@pytest.mark.parametrize(
    "method,url",
    [
        ("post", "/sync/add-product"),
        ("put", "/sync/update-product"),
        ("delete", "/sync/delete-product"),
        ("put", "/sync/update-product-quantity-so"),
    ],
)
def test_missing_auth_header_is_401(client, method, url):
    response = client.request(method.upper(), url, json=BODY)
    assert response.status_code == 401


def test_wrong_secret_is_403(client):
    response = client.post("/sync/add-product", json=BODY, headers={"Authorization": "nope"})
    assert response.status_code == 403
    assert FakeManager.calls == []


def test_add_product_success(client):
    response = client.post("/sync/add-product", json=BODY, headers=AUTH)
    assert response.status_code == 200
    assert response.json() == {"message": "product added successfully"}
    assert FakeManager.calls == [("add", BODY)]


def test_add_product_failed_returns_400_and_notifies(client, telegram):
    FakeManager.result = {"pro_status": "failed", "error": "bridge down"}
    response = client.post("/sync/add-product", json=BODY, headers=AUTH)
    assert response.status_code == 400
    assert response.json()["detail"] == "bridge down"
    assert any("SKU-1" in m for m in telegram.messages)


def test_add_product_partial_failures_notify(client, telegram):
    FakeManager.result = {"pro_status": "added", "categ_status": "failed", "option_status": "failed"}
    response = client.post("/sync/add-product", json=BODY, headers=AUTH)
    assert response.status_code == 200
    assert len(telegram.messages) == 2


def test_update_product(client):
    response = client.put("/sync/update-product", json=BODY, headers=AUTH)
    assert response.json() == {"message": "product updated successfully"}
    assert FakeManager.calls == [("update", BODY)]


def test_delete_product(client):
    response = client.request("DELETE", "/sync/delete-product", json=BODY, headers=AUTH)
    assert response.json() == {"message": "product deleted successfully"}
    assert FakeManager.calls == [("delete", BODY)]


def test_update_product_price(client):
    body = {"item_code": "SKU-1", "price": 500, "price_list": "Standard Selling"}
    response = client.put("/sync/update-product-price", json=body, headers=AUTH)
    assert response.status_code == 200
    assert FakeUpdating.calls == [
        ("price", "SKU-1", 500, "Standard Selling"),
        ("option", "SKU-1", 500, "Standard Selling"),
    ]


def test_update_product_price_validates_body(client):
    response = client.put("/sync/update-product-price", json={"item_code": "SKU-1"}, headers=AUTH)
    assert response.status_code == 422


def test_update_quantity_sle(client):
    response = client.put("/sync/update-product-quantity-sle", json={"item_code": "SKU-2"}, headers=AUTH)
    assert response.status_code == 200
    assert FakeUpdating.calls == [("qty", "SKU-2")]


def test_update_quantity_so_updates_each_item(client):
    body = {"items": [{"item_code": "A"}, {"item_code": "B"}]}
    response = client.put("/sync/update-product-quantity-so", json=body, headers=AUTH)
    assert response.status_code == 200
    assert FakeUpdating.calls == [("qty", "A"), ("qty", "B")]
