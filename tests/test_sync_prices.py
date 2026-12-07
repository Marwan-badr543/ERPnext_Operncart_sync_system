import json

import httpx
import pytest

from app.services.ERPNext_services import item_service
from sync_prices import sync_prices as sp


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    async def _sleep(_):
        return None

    monkeypatch.setattr(sp.asyncio, "sleep", _sleep)


def test_sql_str_escapes_quotes_and_backslashes():
    assert sp._sql_str("O'Brien\\x") == "O\\'Brien\\\\x"
    assert sp._sql_str('Installation TV 55"') == 'Installation TV 55"'


def test_diff_prices_only_changed_known_skus():
    erp = {"A": 100.0, "B": 200.0, "C": 300.0}
    oc = {"A": 100.0, "B": 150.0, "D": 50.0}
    assert sp.diff_prices(erp, oc) == {"B": 200.0}


def test_diff_prices_ignores_float_noise():
    assert sp.diff_prices({"A": 10.00001}, {"A": 10.0}) == {}


async def test_retry_succeeds_after_failures():
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ValueError("boom")
        return "ok"

    assert await sp._retry(flaky, what="test") == "ok"
    assert calls["n"] == 3


async def test_retry_gives_up():
    async def always_fail():
        raise ValueError("boom")

    with pytest.raises(RuntimeError, match="after 5 tries"):
        await sp._retry(always_fail, what="test")


async def test_get_opencart_product_prices(fake_db):
    fake_db.on("SELECT sku, price", data=[{"sku": "A", "price": "10.5"}, {"sku": "B", "price": None}])
    assert await sp.get_opencart_product_prices() == {"A": 10.5, "B": 0.0}


async def test_get_opencart_option_prices_failure_returns_empty(fake_db):
    fake_db.fail_on = "product_option_value"
    assert await sp.get_opencart_option_prices() == {}


async def test_bulk_update_prices_batches(fake_db, monkeypatch):
    monkeypatch.setattr(sp, "UPDATE_BATCH_SIZE", 2)
    updated, failed = await sp.bulk_update_prices("product", "sku", {"A": 1, "B": 2, "C'": 3})
    assert (updated, failed) == (3, [])
    queries = fake_db.find("UPDATE oc_product")
    assert len(queries) == 2
    assert "WHEN 'A' THEN 1.0000 WHEN 'B' THEN 2.0000" in queries[0]
    assert "WHERE sku IN ('A', 'B')" in queries[0]
    assert "WHEN 'C\\'' THEN 3.0000" in queries[1]


async def test_bulk_update_prices_reports_failed_batch(fake_db):
    fake_db.fail_on = "UPDATE"
    updated, failed = await sp.bulk_update_prices("product", "sku", {"A": 1})
    assert (updated, failed) == (0, ["A"])


async def test_get_erp_selling_prices_paginates_and_keeps_latest(monkeypatch):
    monkeypatch.setattr(sp, "ERP_PAGE_SIZE", 2)
    pages = {
        "0": [{"item_code": "A", "price_list_rate": 10}, {"item_code": "A", "price_list_rate": 5}],
        "2": [{"item_code": "B", "price_list_rate": 0}, {"item_code": "C", "price_list_rate": "7"}],
        "4": [{"item_code": "D", "price_list_rate": 1}],
    }
    seen = []

    def handler(request):
        params = dict(request.url.params)
        seen.append(params)
        return httpx.Response(200, json={"data": pages[params["limit_start"]]})

    monkeypatch.setattr(item_service, "_shared_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(sp, "get_shared_client", item_service.get_shared_client)

    prices = await sp.get_erp_selling_prices("Standard Selling")
    assert prices == {"A": 10.0, "C": 7.0, "D": 1.0}
    assert len(seen) == 3
    assert ["price_list", "=", "Standard Selling"] in json.loads(seen[0]["filters"])


async def _run_sync(monkeypatch, fake_db, dry_run):
    async def erp(_):
        return {"A": 20.0, "B": 30.0, "OPT": 5.0}

    monkeypatch.setattr(sp, "get_erp_selling_prices", erp)
    fake_db.on("SELECT sku, price", data=[{"sku": "A", "price": "10"}, {"sku": "B", "price": "30"}, {"sku": "Z", "price": "1"}])
    fake_db.on("SELECT ciopsku", data=[{"ciopsku": "OPT", "price": "4"}])
    await sp.sync_prices("Standard Selling", dry_run)


async def test_sync_prices_updates_only_changes(fake_db, monkeypatch):
    await _run_sync(monkeypatch, fake_db, dry_run=False)
    product_updates = fake_db.find("UPDATE oc_product SET")
    option_updates = fake_db.find("UPDATE oc_product_option_value")
    assert len(product_updates) == 1 and "WHEN 'A' THEN 20.0000" in product_updates[0]
    assert "'B'" not in product_updates[0]
    assert len(option_updates) == 1 and "WHEN 'OPT' THEN 5.0000" in option_updates[0]


async def test_sync_prices_dry_run_writes_nothing(fake_db, monkeypatch):
    await _run_sync(monkeypatch, fake_db, dry_run=True)
    assert not fake_db.find("UPDATE")
