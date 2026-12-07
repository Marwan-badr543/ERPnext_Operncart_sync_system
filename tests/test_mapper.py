from datetime import datetime

from app.mapper.erpnext_to_opencart import ERPToOpencart


def make_payload(**overrides):
    data = {
        "item_name": "JVC TV 55 Smart",
        "item_code": "JVC TV 55",
        "description": "nice tv",
        "disabled": 0,
        "is_stock_item": 1,
        "weight_per_unit": 12.5,
        "image": "/files/tv.png",
    }
    data.update(overrides)
    return {"data": data}


def test_maps_core_fields():
    result = ERPToOpencart(make_payload(), 7, 1999.0).map_erpnext_item_to_opencart_product()
    assert result["name"] == "JVC TV 55 Smart"
    assert result["meta_title"] == "JVC TV 55 Smart"
    assert result["model"] == "JVC TV 55"
    assert result["sku"] == "JVC TV 55"
    assert result["price"] == 1999.0
    assert result["quantity"] == 7
    assert result["status"] == "1"
    assert result["subtract"] == "1"
    assert result["shipping"] == "1"
    assert result["weight"] == "12.5"
    assert result["image"] == "/files/tv.png"
    assert result["store_id"] == "0"
    assert result["seo_keyword"] == "jvc-tv-55"
    assert result["date_available"] == datetime.now().strftime("%Y-%m-%d")


def test_uses_opencart_settings():
    result = ERPToOpencart(make_payload(), 0, 0).map_erpnext_item_to_opencart_product()
    assert result["tax_class_id"] == "9"
    assert result["stock_status_id"] == "5"


def test_disabled_item_maps_to_status_zero():
    result = ERPToOpencart(make_payload(disabled=1), 0, 0).map_erpnext_item_to_opencart_product()
    assert result["status"] == "0"


def test_none_disabled_is_enabled():
    result = ERPToOpencart(make_payload(disabled=None), 0, 0).map_erpnext_item_to_opencart_product()
    assert result["status"] == "1"


def test_non_stock_item_disables_subtract_and_shipping():
    result = ERPToOpencart(make_payload(is_stock_item=0), 0, 0).map_erpnext_item_to_opencart_product()
    assert result["subtract"] == "0"
    assert result["shipping"] == "0"


def test_accepts_flat_payload_without_data_key():
    flat = make_payload()["data"]
    result = ERPToOpencart(flat, 1, 10).map_erpnext_item_to_opencart_product()
    assert result["sku"] == "JVC TV 55"


def test_clean_product_name():
    mapper = ERPToOpencart({}, 0, 0)
    assert mapper.clean_product_name("Installation TV 55\"") == "installation-tv-55"
    assert mapper.clean_product_name("50KG Mobile TV Cart (50\"-75\")") == "50kg-mobile-tv-cart-50-75"
    assert mapper.clean_product_name("A/C   Old") == "ac-old"
