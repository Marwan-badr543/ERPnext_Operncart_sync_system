from app.services.opencart_services.category_addition import CategoryAddition
from conftest import FakeItem


async def test_link_category_inserts_when_not_linked(fake_db):
    fake_db.on("FROM oc_category_description", data=[{"category_id": "3"}])
    result = await CategoryAddition(FakeItem(category="Blender"), 10, "B-1").link_category_to_product()
    assert result == {"categ_status": "success", "message": "category inserted successfully."}
    assert fake_db.find("WHERE name = 'Blender'")
    assert fake_db.find("INSERT INTO oc_product_to_category (product_id, category_id) VALUES (10, 3)")


async def test_link_category_maps_erp_name_to_opencart_name(fake_db):
    fake_db.on("FROM oc_category_description", data=[{"category_id": "8"}])
    await CategoryAddition(FakeItem(category="WATER DISPENSER"), 10, "W-1").link_category_to_product()
    assert fake_db.find("WHERE name = 'Water Dispenser'")


async def test_link_category_already_linked(fake_db):
    fake_db.on("FROM oc_category_description", data=[{"category_id": "3"}])
    fake_db.on("FROM oc_product_to_category", data=[{"category_id": "3"}])
    result = await CategoryAddition(FakeItem(category="Blender"), 10, "B-1").link_category_to_product()
    assert result["message"] == "category already linked to product."
    assert not fake_db.find("INSERT")


async def test_link_category_missing_in_opencart(fake_db):
    result = await CategoryAddition(FakeItem(category="Blender"), 10, "B-1").link_category_to_product()
    assert result["categ_status"] == "failed"
    assert not fake_db.find("INSERT")


async def test_link_category_unmapped_erp_category(fake_db):
    result = await CategoryAddition(FakeItem(category="Not Configured"), 10, "X").link_category_to_product()
    assert result["categ_status"] == "failed"
    assert fake_db.queries == []


async def test_link_category_sql_error_returns_failed(fake_db):
    fake_db.fail_on = "FROM oc_category_description"
    result = await CategoryAddition(FakeItem(category="Blender"), 10, "B-1").link_category_to_product()
    assert result["categ_status"] == "failed"
