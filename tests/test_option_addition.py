import pytest

from app.config.options_configs import option_values, optoins
from app.services.opencart_services.option_addition import OptionAddition
from conftest import FakeItem


@pytest.fixture
def opt():
    return OptionAddition(FakeItem(), {"model": "JVC TV 55 X", "sku": "JVC TV 55 X"})


@pytest.mark.parametrize(
    "code,size",
    [("JVC TV 55 LT-55", 55), ("MAGIC TV 100 PRO", 100), ("No size here", 65)],
)
def test_get_tv_size(opt, code, size):
    assert opt._get_tv_size(code) == size


@pytest.mark.parametrize("size,allowed", [(55, 55), (40, 43), (58, 65), (24, 32), (120, 100)])
def test_get_allowed_installation_size(opt, size, allowed):
    assert opt._get_allowed_installation_size(size) == allowed


def test_installation_option_value_name(opt):
    assert opt._get_installation_option_value_name("JVC TV 58 X") == 'Installation TV 65"'


@pytest.mark.parametrize(
    "code,stand",
    [
        ("TV 43 A", "STAND SG-808 FB"),
        ("TV 55 A", "STAND SG-809 FB"),
        ("TV 75 A", "STAND SG-809 FB"),
        ("TV 85 A", "STAND SG-871"),
        ("TV 24 A", ""),
    ],
)
def test_fixed_stand_code(opt, code, stand):
    assert opt._get_fixed_stand_code(code) == stand


def value_inserts(fake_db):
    return fake_db.find("INSERT INTO oc_product_option_value")


async def test_tv_product_gets_installation_and_bracket_options(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 40}])
    fake_db.on("INSERT INTO oc_product_option (", insert_id=900)
    item = FakeItem(category="JVC", prices={'Installation TV 55"': 300.0})
    result = await OptionAddition(item, {"model": "JVC TV 55 X", "sku": "JVC TV 55 X"}).create_product_options_values()

    assert result["option_status"] == "added"
    product_options = fake_db.find("INSERT INTO oc_product_option (")
    assert f"VALUES (40, {optoins['installation']}, 0)" in product_options[0]
    assert f"VALUES (40, {optoins['tv_brackets']}, 0)" in product_options[1]

    inserts = value_inserts(fake_db)
    assert len(inserts) == 5  # paid + free installation, fixed + moving + cart stands
    assert any("'Installation TV 55\"'" in q and "300.0" in q for q in inserts)
    assert any("'Installation TV Free FOR JVC 75 65 55'" in q for q in inserts)
    assert any("'STAND SG-809 FB'" in q for q in inserts)
    assert any("'STAR GOLD MOVING STAND SG-814MTB'" in q for q in inserts)
    assert any("50KG Mobile TV Cart" in q for q in inserts)


async def test_ac_product_gets_replacement_and_bracket_options(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 41}])
    fake_db.on("INSERT INTO oc_product_option (", insert_id=901)
    item = FakeItem(category="Magic Air Conditioner", prices={"Old Split A/C": -200.0})
    result = await OptionAddition(item, {"model": "AC 1", "sku": "AC 1"}).create_product_options_values()

    assert result["option_status"] == "added"
    inserts = value_inserts(fake_db)
    assert len(inserts) == 4
    split = next(q for q in inserts if "'Old Split A/C'" in q)
    assert "200.0, '-'" in split  # replacement values use abs(price) with '-' prefix
    assert any("'Rubber Bracket'" in q for q in inserts)
    assert any("'Steel Bracket'" in q for q in inserts)


async def test_existing_options_are_not_duplicated(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 40}])
    fake_db.on("FROM oc_product_option WHERE", data=[{"product_option_id": 5}])
    fake_db.on("FROM oc_product_option_value WHERE", data=[{"product_option_value_id": 1}])
    result = await OptionAddition(FakeItem(category="JVC"), {"model": "JVC TV 55", "sku": "JVC TV 55"}).create_product_options_values()
    assert result["option_status"] == "added"
    assert not fake_db.find("INSERT")


async def test_category_without_options_is_skipped(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 40}])
    result = await OptionAddition(FakeItem(category="Blender"), {"model": "B", "sku": "B"}).create_product_options_values()
    assert result == {"option_status": "skipped, no options found"}


async def test_option_failure_cleans_up_options(fake_db):
    fake_db.on("WHERE sku =", data=[{"product_id": 40}])
    fake_db.fail_on = "INSERT INTO oc_product_option ("
    result = await OptionAddition(FakeItem(category="JVC"), {"model": "JVC TV 55", "sku": "JVC TV 55"}).create_product_options_values()
    assert result["option_status"] == "failed"
    assert fake_db.find("DELETE FROM oc_product_option WHERE product_id = 40")
    assert fake_db.find("DELETE FROM oc_product_option_value WHERE product_id = 40")


def test_option_value_ids_config_is_consistent():
    assert option_values["installation"]["with_installation"] == 71
    assert set(optoins) == {"installation", "tv_brackets", "return_old_ac", "ac_bracket"}
