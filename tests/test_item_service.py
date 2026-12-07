import json

import httpx
import pytest

from app.services.ERPNext_services import item_service
from app.services.ERPNext_services.item_service import Item


@pytest.fixture
def erp(monkeypatch):
    """Route the shared httpx client through a programmable mock transport."""
    state = {"handler": None, "requests": []}

    def dispatch(request):
        state["requests"].append(request)
        return state["handler"](request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(dispatch))
    monkeypatch.setattr(item_service, "_shared_client", client)
    yield state


def params_of(request):
    return dict(request.url.params)


def test_item_init_headers():
    item = Item()
    assert item.erp_url == "https://erp.test/api/resource"
    assert item.erp_headers["Authorization"] == "token erp-key:erp-secret"
    assert item.store == ["Stores - SHD"]


async def test_get_category_item_codes(erp):
    erp["handler"] = lambda r: httpx.Response(200, json={"data": [{"item_code": "A"}, {"item_code": "B"}]})
    codes = await Item().get_category_item_codes("JVC")
    assert codes == ["A", "B"]
    req = erp["requests"][0]
    assert req.url.path.endswith("/Item")
    assert params_of(req)["filters"] == '[["item_group", "=", "JVC"]]'


async def test_get_category_item_codes_empty(erp):
    erp["handler"] = lambda r: httpx.Response(200, json={"data": []})
    assert await Item().get_category_item_codes("JVC") == []


async def test_get_category_item_codes_http_error(erp):
    erp["handler"] = lambda r: httpx.Response(500, text="boom")
    with pytest.raises(Exception, match="get_all_item_codes"):
        await Item().get_category_item_codes()


async def test_get_item_data(erp):
    erp["handler"] = lambda r: httpx.Response(200, json={"data": {"item_code": "A"}})
    assert await Item().get_item_data("A") == {"data": {"item_code": "A"}}


async def test_get_item_data_http_error(erp):
    erp["handler"] = lambda r: httpx.Response(404, text="not found")
    with pytest.raises(Exception, match="get_item_data"):
        await Item().get_item_data("A")


async def test_get_item_price(erp):
    erp["handler"] = lambda r: httpx.Response(
        200, json={"data": [{"price_list_rate": 0}, {"price_list_rate": "250.5"}]}
    )
    assert await Item().get_item_price("A") == 250.5
    filters = json.loads(params_of(erp["requests"][0])["filters"])
    assert ["price_list", "=", "Standard Selling"] in filters


async def test_get_item_price_none_found(erp):
    erp["handler"] = lambda r: httpx.Response(200, json={"data": []})
    assert await Item().get_item_price("A") == 0


def test_extract_valid_price_skips_invalid():
    item = Item()
    data = ["junk", {"price_list_rate": None}, {"price_list_rate": "abc"}, {"price_list_rate": 9}]
    assert item._extract_valid_price_from_list(data, "A") == 9.0
    assert item._extract_valid_price_from_list([{"price_list_rate": 0}], "A") == 0
    assert item._extract_valid_price_from_list([], "A") == 0


async def test_get_available_qty_sums_bins(erp):
    erp["handler"] = lambda r: httpx.Response(
        200,
        json={"data": [{"actual_qty": 10, "reserved_qty": 2}, {"actual_qty": 5.0, "reserved_qty": 1}]},
    )
    assert await Item().get_available_qty("A") == 12
    filters = json.loads(params_of(erp["requests"][0])["filters"])
    assert ["Bin", "warehouse", "in", ["Stores - SHD"]] in filters


async def test_get_available_qty_no_stock(erp):
    erp["handler"] = lambda r: httpx.Response(200, json={"data": []})
    assert await Item().get_available_qty("A") == 0


async def test_get_available_qty_http_error(erp):
    erp["handler"] = lambda r: httpx.Response(500)
    with pytest.raises(Exception, match="get_available_qty"):
        await Item().get_available_qty("A")


async def test_get_item_category(erp):
    erp["handler"] = lambda r: httpx.Response(200, json={"data": {"item_group": "JVC"}})
    assert await Item().get_item_category("A") == "JVC"


async def test_get_item_category_retries_then_succeeds(erp):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(500)
        return httpx.Response(200, json={"data": {"item_group": "Blender"}})

    erp["handler"] = handler
    assert await Item().get_item_category("A") == "Blender"
    assert calls["n"] == 3


async def test_get_item_category_gives_up_after_5_tries(erp):
    erp["handler"] = lambda r: httpx.Response(200, json={})
    with pytest.raises(RuntimeError, match="failed to get item category"):
        await Item().get_item_category("A")
    assert len(erp["requests"]) == 5


async def test_shared_client_lifecycle(monkeypatch):
    monkeypatch.setattr(item_service, "_shared_client", None)
    c1 = item_service.get_shared_client()
    assert item_service.get_shared_client() is c1
    await item_service.close_shared_client()
    assert item_service._shared_client is None
    assert c1.is_closed
