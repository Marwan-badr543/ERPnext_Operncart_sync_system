import pytest

from app.services.opencart_services.product_addition import ProductAddition
from app.services.opencart_services.product_deleting import ProductDeleting
from app.services.opencart_services.prodcut_updating import ProductUpdating
from conftest import FakeItem, sql_response


def product_payload(**overrides):
    payload = {
        "name": "Air Fryer 8L",
        "meta_title": "Air Fryer 8L",
        "model": "TAF4414",
        "sku": "TAF4414",
        "price": 1500,
        "quantity": 4,
        "status": "1",
        "subtract": "1",
        "shipping": "1",
        "weight": "3",
        "image": "",
    }
    payload.update(overrides)
    return payload


# ── ProductAddition ──────────────────────────────────────────────────────────
async def test_add_new_product_inserts_everything(fake_db):
    fake_db.on("WHERE sku =", data=[])  # product does not exist yet
    fake_db.on("INSERT INTO oc_product (", insert_id=501)
    fake_db.on("FROM oc_category_description", data=[{"category_id": "9"}])

    item = FakeItem(category="TELIONIX")
    result = await ProductAddition(item, product_payload()).add_product()

    assert result["pro_status"] == "added"
    assert result["product_id"] == 501
    assert result["categ_status"] == "success"
    assert result["option_status"] == "skipped, no options found"

    assert len(fake_db.find("INSERT INTO oc_product_description")) == 2  # languages 1 & 2
    assert fake_db.find("INSERT INTO oc_product_to_store (product_id, store_id) VALUES (501, 0)")
    assert fake_db.find("INSERT INTO oc_product_to_category (product_id, category_id) VALUES (501, 9)")
    insert = fake_db.find("INSERT INTO oc_product (")[0]
    assert "'TAF4414'" in insert and "'1500.0'" in insert and "'4'" in insert


async def test_add_existing_product_is_skipped(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": "77"}])
    result = await ProductAddition(FakeItem(category="TELIONIX"), product_payload()).add_product()
    assert result == {
        "pro_status": "skipped",
        "message": "product Air Fryer 8L already exists",
        "product_id": "77",
    }
    assert not fake_db.find("INSERT")


async def test_add_product_with_unconfigured_category_does_nothing(fake_db):
    result = await ProductAddition(FakeItem(category="Unknown Group"), product_payload()).add_product()
    assert result is None
    assert fake_db.queries == []


async def test_add_product_failure_rolls_back_and_reports_failed(fake_db):
    fake_db.on("WHERE sku =", data=[])
    fake_db.fail_on = "INSERT INTO oc_product ("
    result = await ProductAddition(FakeItem(category="TELIONIX"), product_payload()).add_product()
    assert result["pro_status"] == "failed"
    assert result["product_id"] is None


# ── ProductDeleting ──────────────────────────────────────────────────────────
async def test_delete_product_removes_all_related_rows(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 12}])
    await ProductDeleting("SKU-1").delete_product()

    deletes = fake_db.find("DELETE FROM")
    tables = [q.split("DELETE FROM oc_")[1].split(" ")[0] for q in deletes]
    for table in [
        "product_attribute", "product_description", "product_discount", "product_filter",
        "product_image", "product_option", "product_option_value", "product_related",
        "product_reward", "product_special", "product_to_category", "product_to_download",
        "product_to_layout", "product_to_store", "product_recurring", "review", "seo_url",
        "coupon_product",
    ]:
        assert table in tables
    assert tables[-1] == "product"  # main record deleted last
    assert fake_db.find("WHERE related_id = 12")
    assert fake_db.find("WHERE query = 'product_id=12'")


async def test_delete_missing_product_does_nothing(fake_db):
    await ProductDeleting("missing").delete_product()
    assert not fake_db.find("DELETE")


async def test_delete_product_error_notifies_and_raises(fake_db, telegram):
    fake_db.on("WHERE sku =", data=[{"product_id": 12}])
    fake_db.fail_on = "DELETE FROM oc_product_description"
    with pytest.raises(Exception, match="failed to delete"):
        await ProductDeleting("SKU-1").delete_product()
    assert any("SKU-1" in m for m in telegram.messages)


# ── ProductUpdating ──────────────────────────────────────────────────────────
async def test_update_product_updates_tables_and_category(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 30}])
    fake_db.on("FROM oc_category_description", data=[{"category_id": 4}])
    fake_db.on("FROM oc_product_to_category", data=[{"category_id": 1}])

    await ProductUpdating(FakeItem(category="JVC"), product_payload(status="0")).update_product()

    product_update = fake_db.find("UPDATE oc_product SET")[0]
    assert "model = 'TAF4414'" in product_update and "status = '0'" in product_update
    assert "WHERE product_id = 30" in product_update
    assert fake_db.find("UPDATE oc_product_description SET name = 'Air Fryer 8L'")
    assert fake_db.find("UPDATE oc_product_to_category SET category_id = 4 WHERE product_id = 30")


async def test_update_product_links_category_when_missing(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 30}])
    fake_db.on("FROM oc_category_description", data=[{"category_id": 4}])
    await ProductUpdating(FakeItem(category="JVC"), product_payload()).update_product()
    assert fake_db.find("INSERT INTO oc_product_to_category (product_id, category_id) VALUES (30, 4)")


async def test_update_product_missing_category_notifies(fake_db, telegram):
    fake_db.on("WHERE sku =", data=[{"product_id": 30}])
    await ProductUpdating(FakeItem(category="JVC"), product_payload()).update_product()
    assert any("not exist in opencart" in m for m in telegram.messages)


async def test_update_nonexistent_product_is_noop(fake_db):
    await ProductUpdating(FakeItem(), product_payload()).update_product()
    assert not fake_db.find("UPDATE")


async def test_update_product_failure_raises_and_notifies(fake_db, telegram):
    fake_db.on("WHERE sku =", data=[{"product_id": 30}])
    fake_db.fail_on = "UPDATE oc_product SET"
    with pytest.raises(Exception, match="failed to update"):
        await ProductUpdating(FakeItem(), product_payload()).update_product()
    assert telegram.messages


async def test_update_price_standard_selling(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 30}])
    await ProductUpdating(FakeItem(), {}).update_product_price("SKU1", 999, "Standard Selling")
    assert fake_db.find("UPDATE oc_product SET price = '999' WHERE sku = 'SKU1';")


async def test_update_price_ignores_other_price_lists(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 30}])
    await ProductUpdating(FakeItem(), {}).update_product_price("SKU1", 999, "Wholesale")
    assert not fake_db.find("UPDATE")


async def test_update_price_if_option_only_for_known_option_items(fake_db):
    upd = ProductUpdating(FakeItem(), {})
    await upd.update_price_if_option("Steel Bracket", 150, "Standard Selling")
    await upd.update_price_if_option("Random Item", 150, "Standard Selling")
    await upd.update_price_if_option("Steel Bracket", 150, "Wholesale")
    queries = fake_db.find("UPDATE oc_product_option_value")
    assert queries == ["UPDATE oc_product_option_value SET price = '150' WHERE ciopsku = 'Steel Bracket';"]


async def test_update_quantity_uses_erp_available_qty(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 30}])
    await ProductUpdating(FakeItem(qty=17), {}).update_product_quantity("SKU1")
    assert fake_db.find("UPDATE oc_product SET quantity = '17' WHERE sku = 'SKU1';")


async def test_update_quantity_skips_missing_product(fake_db):
    await ProductUpdating(FakeItem(qty=17), {}).update_product_quantity("SKU1")
    assert not fake_db.find("UPDATE")
